#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
影视仓 / TVBox 配置自动更新脚本
=================================
功能：
  1. 以自建 Worker 订阅清单为准同步 wxNN 源到 config/sources.json：新增缺失、删除已消失（可关闭）
  2. 读取 config/sources.json 中的配置源列表
  3. 对每个源依次尝试"主线 + 备用"多个地址，自动做中文域名 punycode 转换
  4. 校验返回内容是否为合法的 TVBox/影视仓 单仓配置（包含 sites/spiders/lives 等字段）
     或 多仓订阅（顶层含 urls 数组）；hex 加密配置（$#...#$ 魔数头）判为在线并原样透传
  5. 将每个源的最新配置保存到 output/<id>.json
  6. 生成多仓订阅文件 output/多仓订阅.json（可直接填进影视仓的"订阅"或"多仓"）
  7. 生成聚合单仓 output/单仓聚合.json（所有源 sites/lives/parses 合并去重）
  8. 生成 shields 徽章 output/shield.json，并把各源状态写回 README
兼容：本脚本同时兼容 GitHub Actions 自动运行 与 本地手动运行。
在 GitHub Actions 中，环境变量 GITHUB_REPOSITORY 会被自动注入（格式 owner/repo），
用于拼出多仓订阅里指向本仓库 raw 文件的完整 URL。
用法：
  python scripts/update.py
"""
import datetime
import json
import os
import re
import sys
import time
import urllib.parse

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(ROOT, "config", "sources.json")
OUTPUT_DIR = os.path.join(ROOT, "output")

DEFAULT_REPO = "YOUR_USERNAME/tvbox-ysc-config"  # 本地运行时的占位仓库名，GitHub Actions 会自动覆盖

# 注意：部分接口的反爬会针对"完整 Chrome UA"下发挑战页，反而用简洁 UA 能正常返回 JSON
USER_AGENT = "Mozilla/5.0"

TIMEOUT = 15  # 单个地址超时（秒）
MAX_RETRIES = 2  # 单个地址最大尝试次数（仅对超时/连接类瞬态错误重试）
RETRY_BACKOFF = 2  # 重试基础等待秒数
URL_INTERVAL = 1.0  # 每个地址之间的小间隔秒数（降低被限流概率）
SOURCE_INTERVAL = 2  # 每个源之间的间隔秒数（降低被限流概率）

# 自建 Cloudflare Worker 的多仓订阅地址；可用环境变量 WORKER_SUB_URL 覆盖
# 设为 0 / false / none 可关闭自动同步
WORKER_SUB_URL = "https://box.521986.xyz/sub?all=1"
MAX_SOURCES = 60  # 源数量上限，防止误导入把工作流跑爆
# Worker 同步：允许删除 Worker 清单里已消失的 wxNN 源（原有上游源与手动添加的源永不删除）
# 可用环境变量 WORKER_SYNC_DELETE=0/false/none 关闭删除（退回只加不删）
WORKER_SYNC_DELETE = True
# 安全阀：Worker 返回的 URL 少于此数视为异常，跳过删除，防止 Worker 故障导致清空
MIN_WORKER_URLS = 5
# 安全阀：单次删除数超过现存 wxNN 源的此比例视为异常，跳过删除
MAX_DELETE_RATIO = 0.5
# 自引用标记：本仓库 output/ 下的订阅地址，Worker 会把它们同步进 KV，
# 若不拦截会被再次导入为新源，形成无限循环（自己的 output 当自己的源抓）
SELF_OUTPUT_MARKERS = ("raw.githubusercontent.com", "/output/", "tvbox-ysc-config")

# 缓存有效期（天）：源抓取全部失败时，若上次成功时间超过此天数，不再用旧缓存顶替，
# 直接判失败，避免"源已停服却永远显示缓存成功"的僵尸源。
# 设环境变量 CACHE_TTL_DAYS=0 可关闭（退回旧行为：缓存永久有效）。
CACHE_TTL_DAYS = 7
# 缓存时间戳持久化文件：GitHub Actions 每次全新 checkout，文件 mtime 不可靠，
# 因此单独记录每个源"最后成功抓取"的日期，随仓库一起提交。
CACHE_META_FILE = os.path.join(OUTPUT_DIR, ".cache-meta.json")

# 判定"像 TVBox 单仓配置"的顶层字段
TVBOX_KEYS = ("sites", "spiders", "lives", "store", "exts", "parses", "flags")
# 多仓订阅格式：顶层为 urls 数组
MULTI_KEYS = ("urls", "订阅")


def _strip_js_comments(text: str) -> str:
    """剔除 JSON 中内嵌的 // 行注释（部分接口会在字段后追加免责注释）。"""
    lines = text.split("\n")
    cleaned = [ln for ln in lines if not ln.lstrip().startswith("//")]
    return "\n".join(cleaned)


def parse_json_lenient(text: str):
    """宽容解析：去 BOM/空白、剔 // 注释后优先整体 json.loads；
    若接口返回了拼接的多段 JSON，取第一段有效对象。"""
    text = text.lstrip("\ufeff").strip()
    text = _strip_js_comments(text)
    try:
        # strict=False 允许字符串中出现未转义的控制字符（部分接口的 JSON 不规范）
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        # 兼容"返回了多个 JSON 拼接在一起"的接口
        decoder = json.JSONDecoder(strict=False)
        try:
            obj, _ = decoder.raw_decode(text)
            return obj
        except Exception:
            raise


def idn_encode(url: str) -> str:
    """将 URL 中的中文（国际化）域名转成 punycode，避免 DNS 解析失败。
    例如：http://www.饭太硬.com/tv -> http://www.xn--sss604efuw.com/tv
    """
    parsed = urllib.parse.urlsplit(url)
    host = parsed.hostname or ""
    try:
        encoded_host = host.encode("idna").decode("ascii")
    except Exception:
        encoded_host = host  # 已是 ascii 或转换失败，原样使用
    netloc = encoded_host
    if parsed.port:
        netloc = f"{encoded_host}:{parsed.port}"
    return urllib.parse.urlunsplit(
        (parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment)
    )


def absolutize_spider(data, base_url: str):
    """把配置里的相对路径 spider 补全为绝对 URL，避免搬运到 output/ 后 jar 404。

    TVBox 按『配置文件所在目录』解析 spider 里的相对路径（如 ./jar/fan.txt）。
    原始源在 cdn.521986.xyz/gh/qist/tvbox/master/fty.json 时，./jar/fan.txt
    指向 .../master/jar/fan.txt（存在）；搬到本仓库 output/wx01.json 后却指向
    .../output/jar/fan.txt（404），导致该源所有 type=3 爬虫站点失效、首页空白。

    因此在写出前按实际抓取地址补全为绝对 URL，保留 ';md5;...' 校验段。
    已经是 http(s) 开头的绝对地址原样不动；非 dict 或空 spider 直接返回。
    """
    if not isinstance(data, dict):
        return data
    spider = data.get("spider")
    if not isinstance(spider, str) or not spider.strip():
        return data
    parts = spider.strip().split(";")
    first = parts[0].strip()
    if not first or first.startswith(("http://", "https://")):
        return data
    resolved = urllib.parse.urljoin(idn_encode(base_url), first)
    if not resolved.startswith(("http://", "https://")):
        return data
    parts[0] = resolved
    data["spider"] = ";".join(parts)
    return data


def is_valid_tvbox_config(data) -> bool:
    """粗略校验：返回内容是否像 TVBox/影视仓 配置（单仓或多仓订阅）。"""
    if not isinstance(data, dict):
        return False
    if any(key in data for key in TVBOX_KEYS):
        return True
    # 多仓订阅格式：{"urls": [{"name":..., "url":...}, ...]}
    if "urls" in data and isinstance(data.get("urls"), list) and data["urls"]:
        return True
    return False


# hex 加密配置：纯十六进制串，解码后以 $#...#$ 魔数头开头（如肥猫 $#lnezm72swa9qa#$、
# 南风 $#247#$）。这类内容由 TVBox 内置解密器还原，脚本端无法解析成 JSON，
# 因此判"在线"后原样透传，交给 TVBox 解密，不能当普通 JSON 处理。
ENCRYPTED_MAGIC_RE = re.compile(rb"^\$#[^#]{1,40}#\$")


def is_encrypted_tvbox_config(text) -> bool:
    """判断文本是否为 TVBox 可解的 hex 加密配置。"""
    if not isinstance(text, str):
        return False
    s = text.strip()
    if len(s) < 64 or len(s) % 2 != 0:
        return False
    if not all(c in "0123456789abcdefABCDEF" for c in s):
        return False
    try:
        head = bytes.fromhex(s[:128])  # 解码前 64 字节足够判断魔数头
        return bool(ENCRYPTED_MAGIC_RE.match(head))
    except ValueError:
        return False


def _should_retry(err: Exception, resp_text_len: int = -1) -> bool:
    """判断失败是否值得重试：
    - 超时/连接类瞬态错误：重试
    - 空响应 / JSON 解析失败（疑似服务端反爬冷却）：重试（加长等待）
    - 4xx/5xx、返回了内容但结构不对（确定性失败）：不重试
    """
    if isinstance(err, (requests.exceptions.Timeout, requests.exceptions.ConnectionError)):
        return True
    if isinstance(err, requests.exceptions.HTTPError):
        return False  # 4xx/5xx 为确定性失败
    if isinstance(err, json.JSONDecodeError):
        return True  # 空响应或非 JSON，可能是反爬/冷却，给一次机会
    if resp_text_len <= 0:
        return True  # 没有拿到任何内容
    return False


def fetch_config(url: str) -> tuple:
    """抓取单个地址，返回 (data, encrypted)。

    - 普通源：data 为解析后的 JSON dict，encrypted=False
    - hex 加密源：data 为原始 hex 文本（str），encrypted=True，由 TVBox 端解密
    失败时抛出异常。
    """
    target = idn_encode(url)
    last_err = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            resp = requests.get(
                target,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "application/json,text/plain,*/*",
                },
                timeout=TIMEOUT,
                allow_redirects=True,
            )
            resp.raise_for_status()
            text = resp.text or ""
            # 加密源直通：原样透传 hex 文本，不当 JSON 解析
            if is_encrypted_tvbox_config(text):
                return text, True
            data = parse_json_lenient(text)
            if not is_valid_tvbox_config(data):
                raise ValueError("返回内容不是 TVBox 配置（缺少 sites/spiders/lives 或 urls 字段）")
            return data, False
        except Exception as e:  # noqa: BLE001
            last_err = e
            text_len = len(getattr(resp, "text", "") or "") if "resp" in locals() else -1
            if _should_retry(e, text_len) and attempt < MAX_RETRIES:
                wait = RETRY_BACKOFF * attempt * 2
                print(f"      (第 {attempt} 次失败：{e}，{wait}s 后重试)")
                time.sleep(wait)
            else:
                break
    raise last_err


def _merge_list(fetched, field):
    """合并各源中的列表字段（lives/parses/doh 等），按 name/url 去重。"""
    seen = set()
    out = []
    for _sid, _name, data in fetched:
        for item in data.get(field, []) or []:
            if isinstance(item, dict):
                ident = item.get("name") or item.get("url") or json.dumps(
                    item, ensure_ascii=False, sort_keys=True
                )
            else:
                ident = str(item)
            if ident in seen:
                continue
            seen.add(ident)
            out.append(item)
    return out


def merge_configs(fetched):
    """把多个单仓配置合并成一个聚合单仓：
    - 以第一个成功源为基底（保留 spider/logo/wallpaper 等）
    - sites 按 key 去重，重复 key 加源 id 前缀
    - lives/parses/doh/rules/flags/exts 等列表合并去重
    fetched: [(sid, name, data_dict), ...]
    """
    if not fetched:
        return None
    _base_sid, base_name, base = fetched[0]
    merged = {}
    skip = {"sites", "lives", "parses", "doh", "rules", "flags", "exts", "ads"}
    for k, v in base.items():
        if k not in skip:
            merged[k] = v
    merged["warningText"] = (
        f"本配置由 {len(fetched)} 个公开源自动聚合（含{base_name}等），仅供学习交流，请勿商用"
    )

    seen_keys = set()
    sites = []
    for sid, _name, data in fetched:
        for s in data.get("sites", []) or []:
            if not isinstance(s, dict):
                continue
            key = s.get("key")
            if key is None:
                key = json.dumps(s, ensure_ascii=False, sort_keys=True)
            new_key = key
            if key in seen_keys:
                new_key = f"{sid}_{key}"
            if new_key in seen_keys:
                continue
            seen_keys.add(new_key)
            if new_key != key:
                s = dict(s)
                s["key"] = new_key
            sites.append(s)
    merged["sites"] = sites

    for field in ("lives", "parses", "doh", "rules", "flags", "exts"):
        merged[field] = _merge_list(fetched, field)

    return merged


README_PATH = os.path.join(ROOT, "README.md")
STATUS_START = "<!-- STATUS_START -->"
STATUS_END = "<!-- STATUS_END -->"


def update_readme(status, ok_count, total):
    """把各源更新状态以表格形式写回 README（在 STATUS_START/END 标记之间）。"""
    if not os.path.exists(README_PATH):
        return
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()
    if STATUS_START not in readme or STATUS_END not in readme:
        return  # 未放置标记则不改动

    lines = []
    lines.append(f"> 🔄 最近更新：{status['updated_at']}（北京时间） · 成功 **{ok_count}/{total}** 个源")
    lines.append("")
    lines.append("| 配置源 | 状态 | 使用地址 |")
    lines.append("| --- | --- | --- |")
    for s in status["sources"]:
        if s.get("cache_expired"):
            lines.append(f"| {s['name']} | ⏰ 缓存过期 | 源可能已停服，缓存超过 {CACHE_TTL_DAYS} 天，已停止使用 |")
        elif s.get("encrypted"):
            suffix = "（缓存）" if s.get("cached") else ""
            lines.append(f"| {s['name']} | 🔒 加密直通{suffix} | `{s['used_url']}` · TVBox 端解密 |")
        elif s.get("cached"):
            lines.append(f"| {s['name']} | 📦 缓存 | 上次成功配置（本次更新未抓到，沿用缓存） |")
        elif s["ok"]:
            lines.append(f"| {s['name']} | ✅ 成功 | `{s['used_url']}` |")
        else:
            err = (s.get("error") or "").replace("|", "/")
            if len(err) > 60:
                err = err[:57] + "..."
            lines.append(f"| {s['name']} | ❌ 失败 | {err} |")
    block = "\n".join(lines)

    prefix = readme.split(STATUS_START, 1)[0]
    suffix = readme.split(STATUS_END, 1)[1]
    new_readme = f"{prefix}{STATUS_START}\n{block}\n{STATUS_END}{suffix}"
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_readme)


def write_badge(ok_count, total):
    """生成 shields.io endpoint 徽章 JSON。"""
    if total == 0 or ok_count == 0:
        color = "red"
    elif ok_count < total:
        color = "orange"
    else:
        color = "green"
    badge = {
        "schemaVersion": 1,
        "label": "TVBox 配置",
        "message": f"{ok_count}/{total} 可用",
        "color": color,
    }
    with open(os.path.join(OUTPUT_DIR, "shield.json"), "w", encoding="utf-8") as f:
        json.dump(badge, f, ensure_ascii=False, indent=2)


def _next_worker_id(existing_ids, start=1):
    """生成下一个未占用的 wxNN 源 id。"""
    while True:
        sid = f"wx{start:02d}"
        if sid not in existing_ids:
            return sid
        start += 1


def _is_self_output_url(url: str) -> bool:
    """判断 URL 是否为本仓库 output/ 下的自引用订阅地址。

    Worker 的 syncGithubSources 会把本仓库多仓订阅（output/xxx.json）同步进 KV，
    若不拦截，这些地址会被再次当作新源导入 GitHub，形成无限循环。
    """
    if not isinstance(url, str):
        return False
    lower = url.lower()
    return all(marker in lower for marker in SELF_OUTPUT_MARKERS)


def load_cache_meta():
    """读取每个源『最后成功抓取』的日期映射 {sid: 'YYYY-MM-DD'}。

    GitHub Actions 每次都是全新 checkout，output/*.json 的 mtime 会变成
    checkout 时间，不能用来判断缓存年龄，因此单独持久化这个映射文件。
    文件不存在或损坏时返回空字典（视为所有缓存都没有时间戳）。
    """
    try:
        with open(CACHE_META_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_cache_meta(meta):
    """写回缓存时间戳映射，随仓库提交，跨运行持久化。"""
    try:
        with open(CACHE_META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except Exception as e:  # noqa: BLE001
        print(f"[CACHE-META] 写入时间戳失败：{e}")


def cache_is_expired(sid, meta, today):
    """判断某源缓存是否已过期。

    返回 (是否过期, 缓存天数)。没有时间戳记录时按『已过期』处理——
    这样 fork 继承来的历史缓存（如讴歌）首次就会失效，不会继续冒充成功。
    """
    ttl_raw = os.environ.get("CACHE_TTL_DAYS", str(CACHE_TTL_DAYS))
    try:
        ttl = int(ttl_raw)
    except ValueError:
        ttl = CACHE_TTL_DAYS
    if ttl <= 0:
        return False, None  # 关闭 TTL，退回旧行为
    day_str = meta.get(sid)
    if not day_str:
        return True, None  # 无时间戳：视为过期
    try:
        cached_date = datetime.datetime.strptime(day_str, "%Y-%m-%d").date()
        age = (today - cached_date).days
        return age > ttl, age
    except (ValueError, TypeError):
        return True, None


def sync_worker_sources(cfg):
    """以 Worker 订阅清单为准同步 wxNN 源：新增缺失的、删除已消失的。

    规则：
      - 只管理 id 形如 wxNN 的源；原有上游源与手动添加的源永不增删。
      - Worker 清单里的新 URL 追加为 wxNN；已不在清单里的 wxNN 源移除。
      - 自引用 output 地址会被忽略，避免与 Worker 相互同步形成循环。
      - Worker 不可用 / 清单异常（过少或骤减）时只跳过删除，不影响抓取。
    """
    worker_url = os.environ.get("WORKER_SUB_URL", WORKER_SUB_URL)
    if worker_url.strip().lower() in ("0", "false", "none", ""):
        return cfg

    sources = cfg.get("sources", [])

    try:
        resp = requests.get(
            worker_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json,text/plain,*/*",
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        data = parse_json_lenient(resp.text)
    except Exception as e:  # noqa: BLE001
        print(f"[WORKER-SYNC] 拉取订阅清单失败，跳过：{e}")
        return cfg

    incoming = data.get("urls") if isinstance(data, dict) else None
    if not isinstance(incoming, list):
        print("[WORKER-SYNC] 返回内容没有 urls 数组，跳过")
        return cfg

    # 1) 汇总 Worker 清单里的有效 URL，同时过滤自引用地址
    worker_urls = set()
    for item in incoming:
        if not isinstance(item, dict):
            continue
        url = (item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")):
            continue
        if _is_self_output_url(url):
            continue
        worker_urls.add(url)

    # 2) 先算删除：只考察同步前就存在的 wxNN 源，避免新增源稀释比例、绕过安全阀
    delete_enabled = os.environ.get(
        "WORKER_SYNC_DELETE", "1" if WORKER_SYNC_DELETE else "0"
    ).strip().lower() not in ("0", "false", "none", "")
    removed = []
    remove_ids = set()
    if delete_enabled:
        wx_sources = [
            s for s in sources
            if isinstance(s.get("id"), str) and s["id"].startswith("wx") and s["id"][2:].isdigit()
        ]
        candidates = [
            s for s in wx_sources
            if not any(
                isinstance(u, str) and u.strip() in worker_urls
                for u in s.get("urls", [])
            )
        ]
        # 安全阀 1：Worker 清单异常过少，可能是接口故障/清空，拒绝删除
        if len(worker_urls) < MIN_WORKER_URLS:
            print(
                f"[WORKER-SYNC] Worker 有效 URL 仅 {len(worker_urls)} 个 "
                f"(< {MIN_WORKER_URLS})，疑似异常，跳过删除"
            )
        # 安全阀 2：删除比例过高，拒绝删除
        elif candidates and wx_sources and len(candidates) > len(wx_sources) * MAX_DELETE_RATIO:
            print(
                f"[WORKER-SYNC] 待删除 {len(candidates)}/{len(wx_sources)} 个 wx 源 "
                f"超过 {MAX_DELETE_RATIO:.0%}，疑似异常，跳过删除"
            )
        elif candidates:
            remove_ids = {s["id"] for s in candidates}
            removed = [(s["id"], s.get("name", "")) for s in candidates]

    # 3) 新增：Worker 有、sources.json 没有的 URL（已有源保持 name/urls 不变）
    sources = [s for s in sources if s.get("id") not in remove_ids]
    existing_urls = {
        u.strip()
        for s in sources
        for u in s.get("urls", [])
        if isinstance(u, str) and u.strip()
    }
    # 已删除的 id 及 output/ 里残留的 wxNN.json 都视为占用，避免跨运行复用已删编号
    # （output 文件是上一次抓取的产物，扫它可推断历史用过的最大编号）
    used_ids = {s.get("id") for s in sources if s.get("id")} | remove_ids
    try:
        for fn in os.listdir(OUTPUT_DIR):
            stem = os.path.splitext(fn)[0]
            if stem.startswith("wx") and stem[2:].isdigit():
                used_ids.add(stem)
    except OSError:
        pass  # output 目录不存在时忽略
    existing_ids = used_ids

    added = []
    for item in incoming:
        if len(sources) >= MAX_SOURCES:
            print(f"[WORKER-SYNC] 已达上限 {MAX_SOURCES} 个源，停止追加")
            break
        if not isinstance(item, dict):
            continue
        url = (item.get("url") or "").strip()
        if not url.startswith(("http://", "https://")) or _is_self_output_url(url):
            continue
        if url in existing_urls:
            continue
        sid = _next_worker_id(existing_ids)
        name = (item.get("name") or url).strip()
        sources.append({"id": sid, "name": name, "urls": [url]})
        existing_ids.add(sid)
        existing_urls.add(url)
        added.append((sid, name, url))

    cfg["sources"] = sources

    if not added and not removed:
        print("[WORKER-SYNC] 没有新源，也没有需要删除的源")
        return cfg

    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    for sid, name, url in added:
        print(f"[WORKER-SYNC] 新增 {sid} {name} <- {url}")
    for sid, name in removed:
        print(f"[WORKER-SYNC] 删除 {sid} {name}（Worker 清单中已不存在）")
    print(
        f"[WORKER-SYNC] 已写入 sources.json：新增 {len(added)} 个，"
        f"删除 {len(removed)} 个"
    )
    return cfg


def main() -> int:
    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    # 先从自建 Worker 同步新源，再抓取全部配置源
    cfg = sync_worker_sources(cfg)

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    # 东八区时间，便于阅读
    tz = datetime.timezone(datetime.timedelta(hours=8))
    now_str = datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")

    # GitHub Actions 中自动注入 GITHUB_REPOSITORY=owner/repo
    repo = (
        os.environ.get("GITHUB_REPOSITORY")
        or os.environ.get("REPO")
        or DEFAULT_REPO
    )
    raw_base = f"https://gh-proxy.org/https://raw.githubusercontent.com/{repo}/main/output"

    status = {"updated_at": now_str, "repo": repo, "sources": []}
    subscriptions = []
    fetched = []  # [(sid, name, data_dict), ...] 用于聚合单仓

    # 缓存时间戳：用于判断旧缓存是否已超过 TTL（跨运行持久化）
    cache_meta = load_cache_meta()
    today = datetime.datetime.now(tz).date()
    today_str = today.strftime("%Y-%m-%d")

    ok_count = 0
    for src in cfg.get("sources", []):
        name = src.get("name", "未知")
        sid = src.get("id", name)
        urls = src.get("urls", [])

        entry = {"id": sid, "name": name, "ok": False, "used_url": None, "error": None}
        saved = False

        for url in urls:
            try:
                data, encrypted = fetch_config(url)
                out_path = os.path.join(OUTPUT_DIR, f"{sid}.json")
                if encrypted:
                    # 加密源：原样写回 hex 文本（TVBox 端解密），不参与单仓聚合
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(data.strip())
                    entry["encrypted"] = True
                else:
                    data = absolutize_spider(data, url)
                    with open(out_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    fetched.append((sid, name, data))
                entry["ok"] = True
                entry["used_url"] = url
                entry["error"] = None
                subscriptions.append(
                    {"name": name, "url": f"{raw_base}/{sid}.json"}
                )
                ok_count += 1
                saved = True
                # 更新最后成功抓取日期，供 TTL 判断
                cache_meta[sid] = today_str
                tag = "[ENCRYPTED]" if encrypted else "[OK]        "
                print(f"{tag} {name} <- {url}")
                break
            except Exception as e:  # noqa: BLE001
                print(f"[FAIL] {name}  {url}  ->  {e}")
                entry["error"] = str(e)

            # 地址之间稍作间隔，避免被限流
            time.sleep(URL_INTERVAL)

        if not saved:
            # 所有地址都失败：尝试使用上一次成功抓取的缓存文件，
            # 但缓存超过 TTL（或从未记录成功时间）则视为失效，不再顶替。
            expired, age = cache_is_expired(sid, cache_meta, today)
            cache_path = os.path.join(OUTPUT_DIR, f"{sid}.json")
            if expired:
                age_txt = f"{age} 天前" if age is not None else "无成功时间戳"
                entry["cache_expired"] = True
                print(f"[CACHE-EXPIRED] {name}  缓存已过期（{age_txt}），停止使用")
            elif os.path.exists(cache_path):
                try:
                    with open(cache_path, "r", encoding="utf-8") as f:
                        cached_text = f.read().strip()
                    if is_encrypted_tvbox_config(cached_text):
                        # 加密源缓存：hex 文本，直接沿用，不参与聚合
                        subscriptions.append(
                            {"name": name, "url": f"{raw_base}/{sid}.json"}
                        )
                        entry["ok"] = True
                        entry["cached"] = True
                        entry["encrypted"] = True
                        entry["used_url"] = "(缓存·加密)"
                        ok_count += 1
                        saved = True
                        print(f"[CACHE] {name}  使用加密缓存（{age} 天前）")
                    else:
                        cached = json.loads(cached_text)
                        if is_valid_tvbox_config(cached):
                            subscriptions.append(
                                {"name": name, "url": f"{raw_base}/{sid}.json"}
                            )
                            fetched.append((sid, name, cached))
                            entry["ok"] = True
                            entry["cached"] = True
                            entry["used_url"] = "(缓存)"
                            ok_count += 1
                            saved = True
                            print(f"[CACHE] {name}  使用上次缓存配置（{age} 天前）")
                except Exception:
                    pass
            if not saved:
                if expired:
                    entry["error"] = (
                        entry["error"] or f"缓存已超过 {CACHE_TTL_DAYS} 天，源可能已停服"
                    )
                else:
                    entry["error"] = entry["error"] or "所有地址均失败"
                print(f"[FAIL] {name}  全部地址失败（缓存不可用）")
        status["sources"].append(entry)

        # 源之间稍作间隔，避免集中请求被限流
        time.sleep(SOURCE_INTERVAL)

    # 生成多仓订阅文件（影视仓"订阅/多仓"格式）
    sub_path = os.path.join(OUTPUT_DIR, "多仓订阅.json")
    with open(sub_path, "w", encoding="utf-8") as f:
        json.dump({"urls": subscriptions}, f, ensure_ascii=False, indent=2)

    # 生成聚合单仓文件（把所有成功源的 sites/lives/parses 合并成一个单仓）
    merged = merge_configs(fetched)
    merged_path = os.path.join(OUTPUT_DIR, "单仓聚合.json")
    if merged is not None:
        with open(merged_path, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=2)
        print(f"聚合单仓：{merged_path}（共 {len(merged.get('sites', []))} 个站点）")

    # 生成更新状态文件（时间取全部抓取完成之后）
    status["updated_at"] = datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(OUTPUT_DIR, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)

    # 写回缓存时间戳，随仓库提交，跨运行持久化
    save_cache_meta(cache_meta)

    # 生成 shields 徽章并更新 README 状态表
    total = len(cfg.get("sources", []))
    write_badge(ok_count, total)
    update_readme(status, ok_count, total)

    print("\n" + "=" * 50)
    print(f"本次更新：{ok_count}/{total} 个源成功")
    print(f"多仓订阅：{sub_path}")
    if ok_count == 0:
        print("没有任何源更新成功，返回非 0 退出码。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
