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
  7. 体检：探测每个源的 spider jar 是否可达（jar_health.json）+ L2 站点抽样通过率
  8. 按自洽性与实测质量评分，生成 output/best.json 推荐单源（不再做大合并）
  9. 生成 shields 徽章 output/shield.json，并把各源状态写回 README
兼容：本脚本同时兼容 GitHub Actions 自动运行 与 本地手动运行。
在 GitHub Actions 中，环境变量 GITHUB_REPOSITORY 会被自动注入（格式 owner/repo），
用于拼出多仓订阅里指向本仓库 raw 文件的完整 URL。
用法：
  python scripts/update.py
"""
import datetime
import html as _html
import json
import os
import random
import re
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor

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

# ---------- 体检参数（借鉴 tvbox-hub：jar 可达性检查 / L2 站点抽样 / 评分） ----------
MAX_BODY_BYTES = 8 * 1024 * 1024  # 单次响应体上限（8MB），防超大流
JAR_CHECK_TIMEOUT = 8  # 探测 jar 超时（秒）
JAR_PROBE_BYTES = 2048  # 只读 jar 前 2KB，不下载整个包
JAR_MIN_BYTES = 20 * 1024  # 自洽判定：jar 体积需 > 20KB
L2_SAMPLE_N = 4  # 每个源抽样探测的站点数（type 0/1 CMS API）
L2_TIMEOUT = 8  # 单个站点探测超时（秒）
JAR_HEALTH_FILE = os.path.join(OUTPUT_DIR, "jar_health.json")
BEST_FILE = os.path.join(OUTPUT_DIR, "best.json")              # 推荐单源完整 TVBox 配置（直接可用）
BEST_META_FILE = os.path.join(OUTPUT_DIR, "best-meta.json")    # 评分/候选元数据（README 体检面板用）

# ---------- 自动采源参数（借鉴 tvbox-hub：聚合页采集 / 自动发现 / 多仓子线晋升） ----------
# 机器维护的采源池状态独立存 config/auto-pool.json；config/auto.json 输出可直接使用的自动源多仓订阅
# 绝不改动人工/Worker 维护的 config/sources.json
DISCOVERY_CONFIG_FILE = os.path.join(ROOT, "config", "discovery.json")
AUTO_FILE = os.path.join(ROOT, "config", "auto.json")
AUTO_POOL_FILE = os.path.join(ROOT, "config", "auto-pool.json")
AUTO_MAX_ENTRIES = 300       # auto-pool.json 最多保留条目
AUTO_MAX_ACTIVE = 20         # 每轮最多启用多少个自动源参与抓取与订阅
AUTO_NEW_PER_ROUND = 8       # 每轮最多新收录多少个自动源（防一次性灌爆）
AUTO_PRUNE_FAILS = 3         # 采集/发现源连续失败达到此次数即淘汰
PROMOTE_AFTER = 3            # 多仓子线连续可用多少轮晋升为正式自动源
PROMOTE_PRUNE_FAILS = 5      # 子线（含已晋升）连续失败达到此次数即淘汰
CHILDREN_LIMIT = 60          # 每轮最多探测多少条多仓子线
CHILDREN_PER_PARENT = 30     # 单个多仓源每轮最多取多少条子线（避免一个多仓吃满名额）
VERIFY_MAX = 40              # 每轮最多实测多少条新候选
PROBE_WORKERS = 8            # 候选/子线实测并发数
PROBE_TIMEOUT = 8            # 候选/子线实测超时（秒）
PAGE_TIMEOUT = 8             # 聚合页/索引页抓取超时（秒）
AUTO_PAGE_MAX_BYTES = 1_500_000  # 聚合页响应体上限

# 自动发现配置默认值（config/discovery.json 缺失时使用）
DEFAULT_HARVEST_PAGES = [
    "https://yydsys.top/duo",
    "https://xhdwc.tk/0",
    "https://jihulab.com/ygbh1/box/-/raw/main/dcang/dc2.json",
    "https://raw.githubusercontent.com/FongMi/CatVodSpider/main/json/config.json",
]
DEFAULT_INDEX_PAGES = [
    "https://raw.githubusercontent.com/Zhou-Li-Bin/Tvbox-QingNing/main/README.md",
    "https://raw.githubusercontent.com/laoma528/awesome-zhuiju-free/main/README.md",
    "https://raw.githubusercontent.com/youhunwl/TVApp/main/README.md",
]
DEFAULT_QUERIES = ["tvbox", "影视仓", "tvbox config"]

# 聚合页抽 URL 的关键词与黑名单（移植自 tvbox-hub harvest）
_URL_RE = re.compile(r"https?://[^\s\"'<>()\[\]{}]+")
_URL_TRAIL_RE = re.compile(r"[.,;:，。；：、\)\]\"\}>]+$")
_SKIP_SUFFIX_RE = re.compile(
    r"\.(png|jpe?g|gif|webp|svg|ico|css|js|woff2?|ttf|eot|mp4|mp3|zip)(\?|$)", re.I
)
_SKIP_HOST_KW = (
    "github.com/", "gitlab.com/", "gitee.com/", "zhihu.com", "bilibili", "baidu.com",
    "google.com", "bing.com", "youtube", "douyin", "weibo", "taobao", "jd.com",
    "xiaomi.com", "360.cn", "sohu", "163.com", "sina.com", "cloudflare",
    "jsdelivr.net", "unpkg.com", "gravatar", "w3.org", "mozilla.org", "jquery",
    "bootstrap", "miit.gov.cn", "flowus.cn", "allflow.cn", "staticfile.org",
    "cdn.staticfile",
)
_LINE_KW = (
    "/tv", "/box", "/api", ".json", ".txt", "/dc", "kstore", "jundie", "catvod",
    "tvbox", "yingm", "liucn", "nxog", "tspider", "/dm/", "dcang", "仓库", "线路", "接口", "配置",
)
# 明确排除的站点主机（徽章/社交/静态资源），避免把 README 里的装饰链接当配置
_SKIP_HOSTS = (
    "shields.io", "badgen.net", "forthebadge.com", "visitor-badge.laobi.icu",
    "t.me", "telegram.org", "twitter.com", "x.com", "facebook.com", "instagram.com",
    "fonts.googleapis.com", "fonts.gstatic.com",
)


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
            if len(resp.content or b"") > MAX_BODY_BYTES:
                raise ValueError(f"响应体过大（{len(resp.content)} 字节），已跳过")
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


def _extract_jar_url(spider):
    """从 spider 字段提取可下载的 jar URL；类名引用（csp_/py_/js_）或空返回 ""。

    形如 `https://.../fan.txt;md5;xxx`、`img+https://.../a.png;md5;xxx`。
    """
    if not isinstance(spider, str) or not spider.strip():
        return ""
    u = spider.strip().split(";")[0].strip()
    if u.startswith("img+"):
        u = u[4:].strip()
    if not u.startswith(("http://", "https://")):
        return ""
    return u


def check_jar(spider):
    """探测 spider jar 是否可达（只读前 2KB，不下载整包）。

    返回 {"url": 可下载地址, "ok": True/False/None, "size": 字节数或 None}。
    ok=None 表示非 URL 型 spider（类名引用/空），无需探测。
    """
    url = _extract_jar_url(spider)
    if not url:
        return {"url": None, "ok": None, "size": None}
    target = idn_encode(url)
    size = None
    try:
        with requests.get(
            target,
            headers={"User-Agent": USER_AGENT},
            timeout=JAR_CHECK_TIMEOUT,
            stream=True,
            allow_redirects=True,
        ) as resp:
            ok = resp.status_code < 400
            size_hdr = resp.headers.get("Content-Length")
            if size_hdr and size_hdr.isdigit():
                size = int(size_hdr)
            got = 0
            if ok:
                for chunk in resp.iter_content(1024):
                    got += len(chunk)
                    if got >= JAR_PROBE_BYTES:
                        break
                ok = got > 0
            if size is None and got:
                size = None  # 无 Content-Length，体积未知（按可达处理）
            print(f"    [JAR] {'OK ' if ok else 'ERR'} {url[:90]}" + (f" ({size} B)" if size else ""))
            return {"url": url, "ok": ok, "size": size}
    except Exception as e:  # noqa: BLE001
        print(f"    [JAR] ERR {url[:90]} -> {e}")
        return {"url": url, "ok": False, "size": None}


def _site_probe_url(api: str) -> str:
    """拼出 CMS API 探测地址（优先使用已有 ac 参数，否则补 ac=videolist）。"""
    base = api.strip()
    if "ac=" in base:
        return base
    sep = "&" if "?" in base else "?"
    return f"{base}{sep}ac=videolist"


def _probe_site_api(api: str):
    """探测单个 CMS 站点 API 是否可用，返回 (ok, 耗时毫秒)。"""
    target = idn_encode(_site_probe_url(api))
    t0 = time.time()
    try:
        resp = requests.get(
            target,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            timeout=L2_TIMEOUT,
            allow_redirects=True,
        )
        ms = int((time.time() - t0) * 1000)
        if resp.status_code >= 400:
            return False, ms
        text = (resp.text or "").strip()
        if not text:
            return False, ms
        if text[0] in "{[":
            try:
                obj = json.loads(text)
            except Exception:  # noqa: BLE001
                return False, ms
            if isinstance(obj, dict) and ("list" in obj or "class" in obj):
                return True, ms
            return False, ms
        low = text.lower()
        if any(tok in low for tok in ("<rss", "<list", "<video", "<xml", "<!doctype")):
            return True, ms
        return False, ms
    except Exception:  # noqa: BLE001
        return False, int((time.time() - t0) * 1000)


def _is_local_api(api: str) -> bool:
    """判断 API 是否指向本机/内网地址（配置作者写的本地代理，服务端访问不到，跳过抽样）。"""
    try:
        host = (urllib.parse.urlsplit(api).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return True
    if not host:
        return True
    return host in ("localhost", "0.0.0.0", "::1") or host.startswith("127.") or host.endswith(".local")


def sample_sites(data, max_samples=L2_SAMPLE_N):
    """L2 站点抽样：挑 type 0/1（CMS API）站点并发探测，算出通过率。

    只对 CMS 类站点有效；type:3 爬虫站点需要客户端加载 jar 才能验，不在抽样范围。
    返回 {"sampled": n, "passed": k, "pass_rate": 0~1 或 None, "avg_ms": ...}；
    没有可抽样站点时 sampled=0、pass_rate=None。
    """
    if not isinstance(data, dict):
        return None
    candidates = []
    for s in data.get("sites", []) or []:
        if not isinstance(s, dict):
            continue
        if s.get("type") not in (0, 1):
            continue
        api = s.get("api")
        if not isinstance(api, str) or not api.startswith(("http://", "https://")):
            continue
        if _is_local_api(api):
            continue
        candidates.append(s)
    if not candidates:
        return {"sampled": 0, "passed": 0, "pass_rate": None, "avg_ms": None}
    # 优先可搜索站点（更能代表真实使用体验）
    candidates.sort(key=lambda s: 0 if s.get("searchable") == 1 else 1)
    picks = candidates[:max_samples]
    with ThreadPoolExecutor(max_workers=len(picks)) as ex:
        results = list(ex.map(lambda s: _probe_site_api(s.get("api")), picks))
    passed = sum(1 for ok, _ in results if ok)
    times = [ms for ok, ms in results if ok]
    return {
        "sampled": len(picks),
        "passed": passed,
        "pass_rate": round(passed / len(picks), 3),
        "avg_ms": round(sum(times) / len(times)) if times else None,
    }


def is_self_contained(data, jar) -> bool:
    """自洽单仓判定（借鉴 tvbox-hub）：一个配置+一个 jar 由同一作者配套。

    条件：1) 有全局 spider；2) jar 实测可达且体积 >20KB（体积未知时按可达计）；
    3) ≥90% 的 type:3 站点不带自己的 jar（全靠全局 spider）。
    """
    if not isinstance(data, dict):
        return False
    spider = data.get("spider")
    if not isinstance(spider, str) or not spider.strip():
        return False
    if not isinstance(jar, dict) or jar.get("ok") is not True:
        return False
    size = jar.get("size")
    if isinstance(size, int) and size < JAR_MIN_BYTES:
        return False
    sites = [s for s in data.get("sites", []) or [] if isinstance(s, dict)]
    t3 = [s for s in sites if s.get("type") == 3]
    if not t3:
        return True
    no_own_jar = sum(1 for s in t3 if not s.get("jar"))
    return (no_own_jar / len(t3)) >= 0.9


def score_source(entry, data):
    """综合评分（0~110）：40 基础 + L2 通过率×30（未抽样给中性 12）
    + 速度≤20 + 站点数≤10 + 自洽加分 10。非成功源返回 None。"""
    if not isinstance(entry, dict) or not entry.get("ok"):
        return None
    score = 40.0
    l2 = entry.get("l2") or {}
    pr = l2.get("pass_rate") if isinstance(l2, dict) else None
    score += 30.0 * pr if isinstance(pr, (int, float)) else 12.0
    ms = entry.get("fetch_ms")
    if isinstance(ms, (int, float)) and ms > 0:
        score += min(20.0, 20.0 * 1200 / max(ms, 200))
    sites = data.get("sites") if isinstance(data, dict) else None
    n_sites = len(sites) if isinstance(sites, list) else 0
    score += min(10.0, n_sites / 10.0)
    sc = is_self_contained(data, entry.get("jar") or {})
    entry["self_contained"] = sc
    if sc:
        score += 10.0
    return round(score, 1)


def _fill_health(entry, data, jar_health, l2_enabled):
    """为单个源填充 jar 可达性、L2 抽样结果，并登记到 jar_health 汇总。"""
    jar = check_jar(data.get("spider") if isinstance(data, dict) else "")
    entry["jar"] = jar
    if jar.get("url"):
        jar_health[jar["url"]] = bool(jar.get("ok"))
    entry["l2"] = sample_sites(data) if l2_enabled else None


def run_selftest():
    """离线自检（不联网）：验证解析与评分辅助函数，CI 在正式更新前运行。"""
    d = absolutize_spider(
        {"spider": "./jar/fan.txt;md5;abc"}, "https://cdn.example.com/master/fty.json"
    )
    assert d["spider"] == "https://cdn.example.com/master/jar/fan.txt;md5;abc", d["spider"]
    assert absolutize_spider({"spider": "https://a.com/x.jar;md5;1"}, "https://b.com/c.json")[
        "spider"
    ] == "https://a.com/x.jar;md5;1"
    assert parse_json_lenient('// 注释\n{"sites": []}') == {"sites": []}
    hexs = b"$#lnezm72swa9qa#$".hex() + "00" * 40
    assert is_encrypted_tvbox_config(hexs) is True
    assert is_encrypted_tvbox_config('{"sites":[]}') is False
    assert _extract_jar_url("https://a.com/j.jar;md5;xx") == "https://a.com/j.jar"
    assert _extract_jar_url("img+https://a.com/j.png;md5;xx") == "https://a.com/j.png"
    assert _extract_jar_url("csp_SomeSpider") == ""
    assert _extract_jar_url("./jar/a.jar") == ""
    assert _is_local_api("http://127.0.0.1:10079/p/0/proxy/https://x.com/api") is True
    assert _is_local_api("https://suoniapi.com/api.php/provide/vod/") is False
    cfg = {"spider": "https://a.com/j.jar",
           "sites": [{"key": f"s{i}", "type": 3} for i in range(9)]
                    + [{"key": "s9", "type": 3, "jar": "x"}]}
    assert is_self_contained(cfg, {"ok": True, "size": 30000}) is True
    assert is_self_contained(
        {"spider": "https://a.com/j.jar", "sites": [{"key": "a", "type": 3, "jar": "x"}]},
        {"ok": True, "size": 30000},
    ) is False
    assert is_self_contained(cfg, {"ok": False}) is False
    e = {"ok": True, "l2": {"sampled": 4, "passed": 3, "pass_rate": 0.75},
         "fetch_ms": 800, "jar": {"ok": True, "size": 50000}}
    sc = score_source(e, cfg)
    assert isinstance(sc, float) and 40 <= sc <= 110, sc
    assert e.get("self_contained") is True
    st = {"updated_at": "2026-01-01 10:00:00", "sources": [
        {"id": "a", "name": "A", "ok": True, "self_contained": True,
         "jar": {"url": "https://x/j.jar", "ok": True, "size": 100000},
         "l2": {"sampled": 2, "passed": 1, "pass_rate": 0.5}},
        {"id": "b", "name": "B", "ok": False, "jar": {"ok": None},
         "l2": {"sampled": 0, "passed": 0, "pass_rate": None}},
    ]}
    best_d = {
        "id": "a", "name": "A", "url": "https://x/a.json", "score": 100.0,
        "self_contained": True, "jar": {"url": "https://x/j.jar", "ok": True, "size": 100000},
        "l2": {"sampled": 2, "passed": 1, "pass_rate": 0.5},
        "candidates": [{"id": "a", "name": "A", "score": 100.0,
                        "self_contained": True, "url": "https://x/a.json"}],
    }
    jr = {"summary": {"total": 1, "ok": 0, "dead": 1}, "jars": {"https://x/j.jar": False}}
    md = render_health_block(best_d, jr, st)
    assert "推荐单源：A" in md and "1/2 通过 · 50%" in md and "https://x/j.jar" in md, md
    # 自动采源：代理前缀剥离、判重键、候选抽取
    assert _unwrap_proxy("https://gh-proxy.com/https://raw.githubusercontent.com/a/b.json") == "https://raw.githubusercontent.com/a/b.json"
    assert _url_key("https://gh-proxy.com/https://raw.githubusercontent.com/a/b.json/") == _url_key("https://raw.githubusercontent.com/a/b.json")
    assert _url_key("http://szyyds.cn/tv/x.json") == _url_key("https://szyyds.cn/tv/x.json")
    assert _is_public_http("http://127.0.0.1:8080/tv") is False
    assert _is_public_http("https://cdn.example.com/tv.json") is True
    cand = extract_candidate_urls(
        '<a href="https://a.com/tv.json?a=1&amp;b=2">x</a> https://b.com/logo.png '
        'https://www.baidu.com/s?wd=tvbox https://c.com/api/tvbox', limit=10
    )
    assert "https://a.com/tv.json?a=1&b=2" in cand and "https://c.com/api/tvbox" in cand, cand
    assert not any("baidu" in u or "logo.png" in u for u in cand), cand
    # 子线晋升状态机：连续 3 轮可用才晋升；晋升后连续 5 轮失败才淘汰
    ents = []
    ids = set()
    for i in range(1, 3):
        _promote_update(ents, [("https://x.com/a.json", "shiguang", "A", True, 12)], ids, f"2026-01-0{i}")
    assert len(ents) == 1 and not ents[0].get("promoted") and ents[0]["ok_streak"] == 2
    prom, drops = _promote_update(ents, [("https://x.com/a.json", "shiguang", "A", True, 12)], ids, "2026-01-03")
    assert len(prom) == 1 and ents[0]["promoted"] is True and ents[0]["id"] == "auto01", ents
    for i in range(4):
        p2, d2 = _promote_update(ents, [("https://x.com/a.json", "shiguang", "A", False, 0)], ids, f"2026-01-0{i+4}")
        assert not p2 and not d2 and ents
    p3, d3 = _promote_update(ents, [("https://x.com/a.json", "shiguang", "A", False, 0)], ids, "2026-01-08")
    assert not ents and len(d3) == 1, (ents, d3)
    print("[SELFTEST] 全部通过")


README_PATH = os.path.join(ROOT, "README.md")
STATUS_START = "<!-- STATUS_START -->"
STATUS_END = "<!-- STATUS_END -->"
HEALTH_START = "<!-- HEALTH_START -->"
HEALTH_END = "<!-- HEALTH_END -->"


def _fmt_jar(jar):
    """README 里 jar 列的展示文本。"""
    if not isinstance(jar, dict) or jar.get("ok") is None:
        return "—"
    if jar.get("ok"):
        size = jar.get("size")
        if isinstance(size, int) and size > 0:
            kb = size / 1024
            return f"✅ {kb / 1024:.1f}MB" if kb >= 1024 else f"✅ {kb:.0f}KB"
        return "✅"
    return "❌ 不可达"


def _fmt_l2(l2):
    """README 里 L2 站点抽样列的展示文本。"""
    if not isinstance(l2, dict) or not l2.get("sampled"):
        return "—"
    rate = l2.get("pass_rate") or 0
    return f"{l2.get('passed', 0)}/{l2['sampled']}（{rate:.0%}）"


def _status_state_cells(s):
    """状态表中一行的状态列与地址列文本。"""
    if s.get("cache_expired"):
        state_cell = "⏰ 缓存过期"
        addr_cell = f"源可能已停服，缓存超过 {CACHE_TTL_DAYS} 天，已停止使用"
    elif s.get("encrypted"):
        suffix = "（缓存）" if s.get("cached") else ""
        state_cell = f"🔒 加密直通{suffix}"
        addr_cell = f"`{s['used_url']}` · TVBox 端解密"
    elif s.get("cached"):
        state_cell = "📦 缓存"
        addr_cell = "上次成功配置（本次更新未抓到，沿用缓存）"
    elif s["ok"]:
        state_cell = "✅ 成功"
        addr_cell = f"`{s['used_url']}`"
    else:
        state_cell = "❌ 失败"
        err = (s.get("error") or "").replace("|", "/")
        if len(err) > 60:
            err = err[:57] + "..."
        addr_cell = err
    return state_cell, addr_cell


_VIA_LABEL = {"harvest": "聚合页采集", "discover": "自动发现", "promote": "子线晋升"}


def update_readme(status, ok_count, total):
    """把各源更新状态以表格形式写回 README（在 STATUS_START/END 标记之间）。

    人工/Worker 源与自动采源分两张表展示，避免自动源淹没主源列表。
    """
    if not os.path.exists(README_PATH):
        return
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()
    if STATUS_START not in readme or STATUS_END not in readme:
        return  # 未放置标记则不改动

    main_src = [s for s in status["sources"] if not s.get("auto")]
    auto_src = [s for s in status["sources"] if s.get("auto")]
    main_ok = sum(1 for s in main_src if s.get("ok"))
    main_total = len(main_src)

    lines = []
    lines.append(
        f"> 🔄 最近更新：{status['updated_at']}（北京时间） · 主源成功 **{main_ok}/{main_total}**"
        + (
            f" · 自动源 **{sum(1 for s in auto_src if s.get('ok'))}/{len(auto_src)}**"
            if auto_src else ""
        )
    )
    lines.append("")
    lines.append("| 配置源 | 状态 | spider jar | 站点抽样 | 评分 | 使用地址 |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for s in main_src:
        state_cell, addr_cell = _status_state_cells(s)
        lines.append(
            f"| {s['name']} | {state_cell} | {_fmt_jar(s.get('jar'))} | {_fmt_l2(s.get('l2'))}"
            f" | {_fmt_score(s.get('score'))} | {addr_cell} |"
        )
    if auto_src:
        lines.append("")
        lines.append(
            f"**🆕 自动采源（{len(auto_src)} 个，机器维护于 `config/auto.json`，实测通过才收录、连续失败自动淘汰）**"
        )
        lines.append("")
        lines.append("| 配置源 | 来源 | 状态 | spider jar | 站点抽样 | 评分 | 使用地址 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for s in auto_src:
            state_cell, addr_cell = _status_state_cells(s)
            via = _VIA_LABEL.get(s.get("via"), s.get("via") or "自动")
            lines.append(
                f"| {s['name']}（`{s['id']}`） | {via} | {state_cell} | {_fmt_jar(s.get('jar'))}"
                f" | {_fmt_l2(s.get('l2'))} | {_fmt_score(s.get('score'))} | {addr_cell} |"
            )
    block = "\n".join(lines)

    prefix = readme.split(STATUS_START, 1)[0]
    suffix = readme.split(STATUS_END, 1)[1]
    new_readme = f"{prefix}{STATUS_START}\n{block}\n{STATUS_END}{suffix}"
    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(new_readme)


def _fmt_score(score):
    return f"{score:.1f}" if isinstance(score, (int, float)) else "—"


def render_health_block(best, jar_report, status):
    """生成 README 体检面板 Markdown：汇总指标 + 推荐单源 + 候选 Top5 + 失效 jar。"""
    sources = status.get("sources", []) or []
    total = len(sources)
    ok_n = sum(1 for s in sources if s.get("ok"))
    jar_sum = (jar_report or {}).get("summary") or {}
    jar_total = jar_sum.get("total", 0)
    jar_ok = jar_sum.get("ok", 0)
    sampled = [
        s for s in sources
        if isinstance(s.get("l2"), dict) and s["l2"].get("sampled")
    ]
    l2_sampled = sum(s["l2"].get("sampled", 0) for s in sampled)
    l2_passed = sum(s["l2"].get("passed", 0) for s in sampled)
    l2_txt = (
        f"{l2_passed}/{l2_sampled} 通过 · {l2_passed / l2_sampled:.0%}"
        if l2_sampled else "—"
    )
    self_n = sum(1 for s in sources if s.get("self_contained"))
    auto_src = [s for s in sources if s.get("auto")]
    auto_bit = ""
    if auto_src:
        a_ok = sum(1 for s in auto_src if s.get("ok"))
        a_find = sum(1 for s in auto_src if s.get("via") in ("harvest", "discover"))
        a_prom = sum(1 for s in auto_src if s.get("via") == "promote")
        auto_bit = f" ｜ 自动源 **{a_ok}/{len(auto_src)}**（发现 {a_find} · 晋升 {a_prom}）"

    lines = []
    lines.append(f"> 🩺 **体检面板** · 更新于 {status.get('updated_at', '—')}（北京时间）")
    lines.append(">")
    lines.append(
        f"> 抓取成功 **{ok_n}/{total}** ｜ spider jar 可达 **{jar_ok}/{jar_total}**"
        f" ｜ L2 站点抽样 **{len(sampled)} 个源**（{l2_txt}）｜ 自洽单仓 **{self_n}** 个{auto_bit}"
    )
    lines.append("")

    if isinstance(best, dict) and best.get("id"):
        jar = best.get("jar") if isinstance(best.get("jar"), dict) else {}
        l2 = best.get("l2") if isinstance(best.get("l2"), dict) else {}
        self_bit = "自洽单仓 ✅" if best.get("self_contained") else "非自洽"
        lines.append(
            f"**⭐ 推荐单源：{best.get('name')}（`{best.get('id')}`）** —"
            f" 评分 **{_fmt_score(best.get('score'))}** ｜ {self_bit}"
            f" ｜ jar {_fmt_jar(jar)} ｜ L2 {_fmt_l2(l2)}"
        )
        lines.append("")
        lines.append(
            "直接填入 TVBox / 影视仓配置地址："
            "`https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/best.json`"
            f"（当前 `{best.get('id')}`，自动跟随评分更新；固定地址 `{best.get('url')}`）"
        )
        lines.append("")
        lines.append("| 候选 | 配置源 | 评分 | 自洽 | 配置地址 |")
        lines.append("| --- | --- | --- | --- | --- |")
        for i, c in enumerate(best.get("candidates") or [], 1):
            mark = "⭐" if i == 1 else str(i)
            lines.append(
                f"| {mark} | {c.get('name')}（`{c.get('id')}`） | {_fmt_score(c.get('score'))}"
                f" | {'✅' if c.get('self_contained') else '—'} | `{c.get('url')}` |"
            )
    else:
        lines.append("_本次没有可推荐的源。_")
    lines.append("")

    dead = [
        u for u, ok in ((jar_report or {}).get("jars") or {}).items() if not ok
    ]
    if dead:
        lines.append(
            f"**❌ spider jar 不可达（{len(dead)}）**：" + "、".join(f"`{u}`" for u in dead)
        )
    else:
        lines.append("**✅ 全部 spider jar 可达**")
    lines.append("")
    lines.append(
        "原始数据：[`best-meta.json`](output/best-meta.json) · [`jar_health.json`](output/jar_health.json)"
        " · [`status.json`](output/status.json)"
    )
    return "\n".join(lines)


def update_readme_health(best, jar_report, status):
    """把体检面板写回 README（在 HEALTH_START/END 标记之间）。"""
    if not os.path.exists(README_PATH):
        return
    with open(README_PATH, "r", encoding="utf-8") as f:
        readme = f.read()
    if HEALTH_START not in readme or HEALTH_END not in readme:
        return  # 未放置标记则不改动
    block = render_health_block(best, jar_report, status)
    prefix = readme.split(HEALTH_START, 1)[0]
    suffix = readme.split(HEALTH_END, 1)[1]
    new_readme = f"{prefix}{HEALTH_START}\n{block}\n{HEALTH_END}{suffix}"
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


# ===================== 自动采源：聚合页采集 / 自动发现 / 子线晋升 =====================

def _auto_enabled(env_name: str) -> bool:
    """自动采源开关：环境变量设为 0/false/none 即关闭。"""
    return os.environ.get(env_name, "1").strip().lower() not in ("0", "false", "none", "")


_PROXY_WRAP_RE = re.compile(r"^https?://[^/]+/(https?://.+)$", re.I)


def _unwrap_proxy(url: str) -> str:
    """剥离套在配置地址外的代理前缀（如 gh-proxy.com/https://raw...）。"""
    u = (url or "").strip()
    for _ in range(3):
        m = _PROXY_WRAP_RE.match(u)
        if not m:
            break
        u = m.group(1)
    return u


def _url_key(url: str) -> str:
    """判重键：剥代理前缀 + 中文域名转 punycode + host 小写 + 去尾斜杠。

    不区分 http / https（同一地址两种写法视为同一源），保留路径与查询串。
    """
    u = _unwrap_proxy(url)
    if not u:
        return ""
    try:
        u = idn_encode(u)
        p = urllib.parse.urlsplit(u)
    except Exception:  # noqa: BLE001
        return u.lower()
    host = (p.hostname or "").lower()
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    path = p.path.rstrip("/")
    return f"{host}{port}{path}" + (f"?{p.query}" if p.query else "")


def _build_promote_known(cfg, auto_entries):
    """子线展开的已收录集合：正式源 + 采集/发现源 + 已晋升子线（不含尚未晋升的子线候选，
    否则候选被跳过就永远攒不够连续可用轮数）。"""
    keys = {
        _url_key(u)
        for s in cfg.get("sources", [])
        for u in s.get("urls", [])
        if isinstance(u, str) and u.strip()
    }
    for e in auto_entries:
        if not isinstance(e, dict) or not e.get("url"):
            continue
        if e.get("via") == "promote" and not e.get("promoted"):
            continue
        keys.add(_url_key(e["url"]))
    return keys


def _is_public_http(url) -> bool:
    """只接受公网 http(s) 地址，过滤 localhost / 内网 IP，避免候选指向本机。"""
    if not isinstance(url, str):
        return False
    u = url.strip()
    if not u.startswith(("http://", "https://")):
        return False
    try:
        host = (urllib.parse.urlsplit(u).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    if not host or host in ("localhost", "0.0.0.0", "::1") or host.endswith(".local"):
        return False
    if host.startswith(("127.", "10.", "192.168.", "169.254.")):
        return False
    if host.startswith("172."):
        try:
            if 16 <= int(host.split(".")[1]) <= 31:
                return False
        except Exception:  # noqa: BLE001
            pass
    return True


def _name_hint(url: str) -> str:
    """从 URL 生成可读短名：优先文件名（如 wex.json -> wex），否则用域名。"""
    try:
        p = urllib.parse.urlsplit(idn_encode(url))
        base = os.path.basename(p.path.rstrip("/"))
        stem = os.path.splitext(base)[0].strip()
        host = (p.hostname or "").replace("www.", "")
        if stem and len(stem) <= 12 and all(c.isalnum() or c in "-_" for c in stem):
            return stem
        return host[:16] or "自动源"
    except Exception:  # noqa: BLE001
        return "自动源"


def extract_candidate_urls(text: str, limit: int = 60):
    """从聚合页/索引页文本中抽取疑似配置地址：先反转义 HTML，再按关键词过滤。"""
    if not text:
        return []
    raw = _html.unescape(text)
    out = []
    for m in _URL_RE.findall(raw):
        u = _URL_TRAIL_RE.sub("", m)
        low = u.lower()
        if not low.startswith("http"):
            continue
        if _SKIP_SUFFIX_RE.search(low):
            continue
        if any(k in low for k in _SKIP_HOST_KW):
            continue
        try:
            host = (urllib.parse.urlsplit(u).hostname or "").lower()
        except Exception:  # noqa: BLE001
            continue
        if any(host == h or host.endswith("." + h) for h in _SKIP_HOSTS):
            continue
        if ".html" in low or "/app/" in low or "/soft" in low or "/zt" in low:
            continue
        if not any(k in low for k in _LINE_KW):
            continue
        if u not in out:
            out.append(u)
        if len(out) >= limit:
            break
    return out


def load_discovery_config():
    """读取 config/discovery.json（聚合页/索引页/搜索词），缺失时退回内置默认值。"""
    cfg = {}
    try:
        with open(DISCOVERY_CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:  # noqa: BLE001
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    return {
        "aggregator_pages": cfg.get("aggregator_pages") or DEFAULT_HARVEST_PAGES,
        "index_pages": cfg.get("index_pages") or DEFAULT_INDEX_PAGES,
        "queries": cfg.get("queries") or DEFAULT_QUERIES,
    }


def load_auto_entries():
    """读取机器维护的采源池 config/auto-pool.json；兼容旧版 config/auto.json 的 entries 一次性迁移。"""
    for path in (AUTO_POOL_FILE, AUTO_FILE):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:  # noqa: BLE001
            continue
        entries = data.get("entries") if isinstance(data, dict) else None
        if isinstance(entries, list):
            return entries
    return []


def save_auto_entries(entries, now_str: str):
    """写回自动采源池 config/auto-pool.json（机器维护，与人工 sources.json 严格隔离）。"""
    clean = [e for e in entries if isinstance(e, dict) and e.get("url")]
    clean.sort(
        key=lambda e: (
            1 if e.get("promoted") else 0,
            e.get("last_ok") or "",
            int(e.get("ok") or 0),
        ),
        reverse=True,
    )
    clean = clean[:AUTO_MAX_ENTRIES]
    data = {
        "_说明": (
            "由 scripts/update.py 自动维护的采源池：via=harvest 聚合页采集 / discover 自动发现 / "
            "promote 多仓子线晋升。采集与发现源实测解析通过才入库，连续失败 "
            f"{AUTO_PRUNE_FAILS} 次淘汰；子线连续可用 {PROMOTE_AFTER} 轮晋升、连续失败 "
            f"{PROMOTE_PRUNE_FAILS} 次淘汰。人工源请写 config/sources.json。"
        ),
        "updated_at": now_str,
        "entries": clean,
    }
    with open(AUTO_POOL_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def write_auto_subscription(active_auto, raw_base: str):
    """把本轮启用的自动源写成标准多仓订阅 config/auto.json，可直接填进 TVBox/Worker。"""
    urls = []
    for e in active_auto:
        if not isinstance(e, dict) or not e.get("id"):
            continue
        sid = e["id"]
        if not os.path.exists(os.path.join(OUTPUT_DIR, f"{sid}.json")):
            continue
        urls.append({"name": e.get("name") or sid, "url": f"{raw_base}/{sid}.json"})
    with open(AUTO_FILE, "w", encoding="utf-8") as f:
        json.dump({"urls": urls}, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return len(urls)


def _auto_id(existing_ids, start: int = 1) -> str:
    """生成下一个未占用的 autoNN 编号。"""
    while True:
        sid = f"auto{start:02d}"
        if sid not in existing_ids:
            return sid
        start += 1


def _get_text(url: str, timeout: float = PAGE_TIMEOUT, max_bytes: int = AUTO_PAGE_MAX_BYTES):
    """抓取页面文本（聚合页/README），失败或过大返回 None。"""
    try:
        resp = requests.get(
            idn_encode(url),
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            timeout=timeout,
            allow_redirects=True,
        )
        if resp.status_code >= 400:
            return None
        if len(resp.content or b"") > max_bytes:
            return None
        return resp.text or ""
    except Exception:  # noqa: BLE001
        return None


def probe_config(url: str):
    """单次抓取 + 解析（不重试），用于候选/子线实测。失败抛异常；加密源视为不可用。"""
    resp = requests.get(
        idn_encode(url),
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/plain,*/*"},
        timeout=PROBE_TIMEOUT,
        allow_redirects=True,
    )
    resp.raise_for_status()
    if len(resp.content or b"") > MAX_BODY_BYTES:
        raise ValueError("响应体过大")
    text = resp.text or ""
    if is_encrypted_tvbox_config(text):
        raise ValueError("加密配置，跳过")
    data = parse_json_lenient(text)
    if not is_valid_tvbox_config(data):
        raise ValueError("不是 TVBox 配置")
    return data


def harvest_candidates(pages):
    """通道 1：抓聚合页，按关键词抽取候选 URL。返回 [(url, "harvest", name)]。"""
    pages = [p for p in pages if isinstance(p, str) and p.startswith(("http://", "https://"))]
    if not pages:
        return []
    found = []

    def work(page):
        text = _get_text(page)
        return extract_candidate_urls(text, limit=60) if text else []

    with ThreadPoolExecutor(max_workers=4) as ex:
        for i, (page, urls) in enumerate(zip(pages, ex.map(work, pages)), 1):
            if urls:
                print(f"    [HARVEST] {i}/{len(pages)} 页抽出 {len(urls)} 条 <- {page[:70]}")
                found.extend((u, "harvest", _name_hint(u)) for u in urls)
    print(f"[HARVEST] 抓取 {len(pages)} 个聚合页，共抽到候选 {len(found)} 条")
    return found


def discover_candidates(dcfg, token: str = ""):
    """通道 2：索引页 README / Codeberg 搜索 / GitHub 搜索+jsDelivr 文件树。"""
    out = []
    # 2a) 索引页（awesome 清单 / 聚合仓库 README）
    for page in dcfg.get("index_pages") or []:
        text = _get_text(page, max_bytes=600_000)
        if not text:
            continue
        got = 0
        for u in extract_candidate_urls(text, limit=80):
            path = urllib.parse.urlsplit(u).path.rstrip("/").lower()
            if not (path.endswith((".json", ".txt")) or path.endswith(("/tv", "/box"))):
                continue
            out.append((u, "discover", _name_hint(u)))
            got += 1
        if got:
            print(f"    [INDEX] {page[:70]} -> {got} 条")
    queries = dcfg.get("queries") or DEFAULT_QUERIES
    # 2b) Codeberg 公开搜索（Gitea API，无需 token）
    for q in queries:
        try:
            r = requests.get(
                "https://codeberg.org/api/v1/repos/search",
                params={"q": q, "limit": 10, "sort": "updated"},
                headers={"User-Agent": USER_AGENT},
                timeout=5,
            )
            repos = r.json().get("data", []) if r.status_code < 400 else []
        except Exception:  # noqa: BLE001
            repos = []
        for repo in (repos or [])[:4]:
            full = repo.get("full_name") or ""
            branch = repo.get("default_branch") or "main"
            if not full:
                continue
            try:
                cr = requests.get(
                    f"https://codeberg.org/api/v1/repos/{full}/contents",
                    params={"ref": branch},
                    headers={"User-Agent": USER_AGENT},
                    timeout=5,
                )
                items = cr.json() if cr.status_code < 400 else []
            except Exception:  # noqa: BLE001
                items = []
            if not isinstance(items, list):
                continue
            picked = 0
            for it in items:
                if picked >= 2:
                    break
                if it.get("type") != "file":
                    continue
                name = it.get("name") or ""
                if not name.lower().endswith((".json", ".txt")):
                    continue
                if (it.get("size") or 0) < 2000:
                    continue
                u = f"https://codeberg.org/{full}/raw/branch/{branch}/{urllib.parse.quote(name)}"
                out.append((u, "discover", _name_hint(u)))
                picked += 1
    # 2c) GitHub 仓库搜索（需 token）+ jsDelivr 文件树枚举根目录配置
    if token:
        for q in queries:
            try:
                sr = requests.get(
                    "https://api.github.com/search/repositories",
                    params={"q": q, "sort": "updated", "per_page": 10},
                    headers={
                        "User-Agent": USER_AGENT,
                        "Accept": "application/vnd.github+json",
                        "Authorization": f"Bearer {token}",
                    },
                    timeout=PAGE_TIMEOUT,
                )
                items = sr.json().get("items", []) if sr.status_code < 400 else []
            except Exception:  # noqa: BLE001
                items = []
            for repo in (items or [])[:5]:
                full = repo.get("full_name") or ""
                branch = repo.get("default_branch") or "main"
                if not full:
                    continue
                try:
                    tr = requests.get(
                        f"https://data.jsdelivr.com/v1/packages/gh/{full}@{branch}",
                        headers={"User-Agent": USER_AGENT},
                        timeout=PAGE_TIMEOUT,
                    )
                    files = tr.json().get("files", []) if tr.status_code < 400 else []
                except Exception:  # noqa: BLE001
                    files = []
                picked = 0
                for f in files or []:
                    if picked >= 2:
                        break
                    if f.get("type") != "file":
                        continue
                    name = f.get("name") or ""
                    if "/" in name or not name.lower().endswith((".json", ".txt")):
                        continue
                    if (f.get("size") or 0) < 2000:
                        continue
                    u = f"https://raw.githubusercontent.com/{full}/{branch}/{urllib.parse.quote(name)}"
                    out.append((u, "discover", _name_hint(u)))
                    picked += 1
    else:
        print("[DISCOVER] 未提供 GITHUB_TOKEN，跳过 GitHub 搜索通道（仅索引页 + Codeberg）")
    print(f"[DISCOVER] 索引页/Codeberg/GitHub 共发现候选 {len(out)} 条")
    return out


def run_discovery(auto_entries, auto_ids, known_keys, today_str):
    """执行聚合页采集 + 自动发现；候选实测解析通过才写入 auto_entries。"""
    if not _auto_enabled("AUTO_SOURCES"):
        print("[DISCOVER] AUTO_SOURCES=0，跳过自动采源")
        return []
    dcfg = load_discovery_config()
    cands = []
    if _auto_enabled("HARVEST"):
        cands += harvest_candidates(dcfg.get("aggregator_pages") or [])
    if _auto_enabled("DISCOVER"):
        cands += discover_candidates(dcfg, os.environ.get("GITHUB_TOKEN", "") or "")
    uniq = {}
    for url, via, name in cands:
        if not _is_public_http(url) or _is_self_output_url(url):
            continue
        k = _url_key(url)
        if not k or k in known_keys or k in uniq:
            continue
        uniq[k] = (url, via, name)
    pool = list(uniq.values())
    # 每轮随机抽取一批实测：候选池常大于单轮实测上限，固定顺序会导致总卡在同一批失败候选上
    random.shuffle(pool)
    items = pool[:VERIFY_MAX]
    if not items:
        print("[DISCOVER] 没有新的候选可实测")
        return []
    print(f"[DISCOVER] 去重后新候选 {len(uniq)} 条，随机抽 {len(items)} 条并发实测解析 ...")

    def work(item):
        url, via, name = item
        try:
            data = probe_config(url)
        except Exception:  # noqa: BLE001
            return None
        sites = data.get("sites") if isinstance(data.get("sites"), list) else []
        if not sites:
            return None  # 只收单仓（多仓交给子线晋升通道处理）
        nm = str(data.get("name") or "").strip() or name
        return {"url": url, "via": via, "name": nm[:20], "sites": len(sites)}

    results = []
    with ThreadPoolExecutor(max_workers=PROBE_WORKERS) as ex:
        for r in ex.map(work, items):
            if r:
                results.append(r)
    results.sort(key=lambda r: -(r.get("sites") or 0))
    added = []
    for r in results[:AUTO_NEW_PER_ROUND]:
        sid = _auto_id(auto_ids)
        auto_ids.add(sid)
        e = {
            "id": sid,
            "name": r["name"] or _name_hint(r["url"]),
            "url": r["url"],
            "via": r["via"],
            "first_seen": today_str,
            "last_ok": today_str,
            "ok": 1,
            "fail": 0,
            "sites": r["sites"],
        }
        auto_entries.append(e)
        added.append(e)
        known_keys.add(_url_key(r["url"]))
        print(
            f"[DISCOVER] + {sid} {e['name']} [{r['via']}] sites={r['sites']} <- {r['url'][:90]}"
        )
    print(f"[DISCOVER] 实测通过 {len(results)} 条，本轮收录 {len(added)} 条")
    return added


def _promote_update(auto_entries, observations, auto_ids, today_str):
    """根据本轮多仓子线实测结果更新晋升状态（纯状态机，便于离线自检）。

    observations: [(url, parent_sid, name, ok, sites)]
    返回 (新晋升列表, 被淘汰列表)。
    """
    promotions, drops = [], []
    by_key = {
        _url_key(e.get("url", "")): e
        for e in auto_entries
        if isinstance(e, dict) and e.get("via") == "promote"
    }
    for url, parent, name, ok, sites in observations:
        k = _url_key(url)
        if not k:
            continue
        e = by_key.get(k)
        if e is None:
            if not ok:
                continue  # 新出现的失败子线不值得记录
            e = {
                "id": None,
                "name": (name or _name_hint(url))[:20],
                "url": url,
                "via": "promote",
                "parent": parent,
                "first_seen": today_str,
                "last_ok": today_str,
                "ok": 0,
                "fail": 0,
                "sites": int(sites or 0),
                "ok_streak": 1,
                "fail_streak": 0,
                "promoted": False,
            }
            auto_entries.append(e)
            by_key[k] = e
            continue
        if ok:
            e["ok_streak"] = int(e.get("ok_streak") or 0) + 1
            e["fail_streak"] = 0
            e["last_ok"] = today_str
            e["sites"] = max(int(e.get("sites") or 0), int(sites or 0))
            if not e.get("promoted") and e["ok_streak"] >= PROMOTE_AFTER:
                e["promoted"] = True
                e["promoted_at"] = today_str
                if not e.get("id"):
                    sid = _auto_id(auto_ids)
                    auto_ids.add(sid)
                    e["id"] = sid
                promotions.append(e)
        else:
            e["fail_streak"] = int(e.get("fail_streak") or 0) + 1
            e["ok_streak"] = 0
    for e in list(auto_entries):
        if isinstance(e, dict) and e.get("via") == "promote":
            if int(e.get("fail_streak") or 0) >= PROMOTE_PRUNE_FAILS:
                auto_entries.remove(e)
                drops.append(e)
    return promotions, drops


def expand_sub_lines(multi_sources, auto_entries, auto_ids, known_keys, today_str):
    """展开本轮多仓源的子线，连续可用达 PROMOTE_AFTER 轮的子线晋升为自动源。"""
    if not _auto_enabled("PROMOTE"):
        print("[PROMOTE] PROMOTE=0，跳过子线展开")
        return [], []
    children = []
    seen = set()
    per_parent = {}
    for sid, data in multi_sources:
        for item in data.get("urls") or []:
            if isinstance(item, dict):
                u = str(item.get("url") or "").strip()
                nm = str(item.get("name") or "").strip()
            elif isinstance(item, str):
                u = item.strip()
                nm = ""
            else:
                continue
            if not _is_public_http(u) or _is_self_output_url(u):
                continue
            k = _url_key(u)
            if not k or k in known_keys or k in seen:
                continue
            if per_parent.get(sid, 0) >= CHILDREN_PER_PARENT:
                continue
            seen.add(k)
            per_parent[sid] = per_parent.get(sid, 0) + 1
            children.append((u, sid, nm))
    total = len(children)
    children = children[:CHILDREN_LIMIT]
    if not children:
        print("[PROMOTE] 多仓里没有新的可探测子线")
        return [], []
    print(f"[PROMOTE] 多仓子线 {total} 条，取前 {len(children)} 条并发实测 ...")

    def work(child):
        u, parent, nm = child
        try:
            data = probe_config(u)
        except Exception:  # noqa: BLE001
            return (u, parent, nm, False, 0)
        sites = data.get("sites") if isinstance(data.get("sites"), list) else []
        return (u, parent, nm, bool(sites), len(sites))

    with ThreadPoolExecutor(max_workers=PROBE_WORKERS) as ex:
        obs = list(ex.map(work, children))
    promotions, drops = _promote_update(auto_entries, obs, auto_ids, today_str)
    for e in promotions:
        print(
            f"[PROMOTE] 晋升 {e.get('id')} {e.get('name')}（连续 {e.get('ok_streak')} 轮可用）"
            f" <- {e['url'][:90]}"
        )
    for e in drops:
        print(
            f"[PROMOTE] 淘汰 {e.get('name')}（连续 {e.get('fail_streak')} 轮失败）{e['url'][:80]}"
        )
    ok_n = sum(1 for o in obs if o[3])
    print(f"[PROMOTE] 子线实测 {ok_n}/{len(obs)} 可用")
    return promotions, drops


def select_active_auto(auto_entries):
    """本轮参与抓取/订阅的自动源：采集发现源未超失败阈值 + 已晋升子线，按轮数/站点数排序取前 N。"""
    cands = []
    for e in auto_entries:
        if not isinstance(e, dict) or not e.get("id") or not e.get("url"):
            continue
        via = e.get("via")
        if via == "promote":
            if e.get("promoted"):
                cands.append(e)
        else:
            if int(e.get("fail") or 0) < AUTO_PRUNE_FAILS:
                cands.append(e)
    cands.sort(
        key=lambda e: (
            -int(e.get("ok") or 0),
            -int(e.get("sites") or 0),
            e.get("id") or "",
        )
    )
    return cands[:AUTO_MAX_ACTIVE]


def remove_auto_output(sid: str):
    """淘汰自动源时顺带删掉其遗留的 output/<id>.json，避免产物继续指向失效地址。"""
    if not sid:
        return
    path = os.path.join(OUTPUT_DIR, f"{sid}.json")
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError:
        pass


def main() -> int:
    # 离线自检模式：CI 在正式更新前先跑一次，验证辅助函数没被改坏
    if "--selftest" in sys.argv:
        run_selftest()
        return 0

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
    # 自建 CDN 直连，避开 gh-proxy.org 的 403/旧缓存，用于直接可填的订阅地址
    cdn_base = f"https://cdn.521986.xyz/{repo}/main/output"

    status = {"updated_at": now_str, "repo": repo, "sources": []}
    subscriptions = []
    jar_health = {}  # jar_url -> bool
    scored = []  # [(score, sid, name, entry)]

    # 缓存时间戳：用于判断旧缓存是否已超过 TTL（跨运行持久化）
    cache_meta = load_cache_meta()
    today = datetime.datetime.now(tz).date()
    today_str = today.strftime("%Y-%m-%d")
    # L2 站点抽样开关：环境变量 L2_SAMPLE=0/false/none 可关闭（省时间）
    l2_enabled = os.environ.get("L2_SAMPLE", "1").strip().lower() not in ("0", "false", "none", "")

    # 自动采源：加载采源池 config/auto.json，跑聚合页采集 + 自动发现，挑出本轮启用的自动源
    auto_entries = load_auto_entries()
    auto_ids = {
        e.get("id") for e in auto_entries if isinstance(e, dict) and e.get("id")
    }
    try:
        for fn in os.listdir(OUTPUT_DIR):
            stem = os.path.splitext(fn)[0]
            if stem.startswith("auto") and stem[4:].isdigit():
                auto_ids.add(stem)
    except OSError:
        pass
    known_keys = {
        _url_key(u)
        for s in cfg.get("sources", [])
        for u in s.get("urls", [])
        if isinstance(u, str) and u.strip()
    }
    known_keys |= {
        _url_key(e.get("url", ""))
        for e in auto_entries
        if isinstance(e, dict) and e.get("url")
    }
    new_auto = run_discovery(auto_entries, auto_ids, known_keys, today_str)
    active_auto = select_active_auto(auto_entries)
    print(
        f"[AUTO] 采源池 {len(auto_entries)} 条，本轮启用 {len(active_auto)} 条"
        f"（新收录 {len(new_auto)}）"
    )
    run_sources = list(cfg.get("sources", [])) + [
        {
            "id": e["id"],
            "name": e.get("name") or e["id"],
            "urls": [e["url"]],
            "_auto": True,
            "_via": e.get("via"),
            "_entry": e,
        }
        for e in active_auto
    ]

    ok_count = 0
    auto_fresh = {}  # 自动源本轮是否"新鲜抓取成功"（不算缓存回退）
    multi_sources = []  # [(sid, data)] 本轮抓到的多仓配置，用于子线晋升
    for src in run_sources:
        name = src.get("name", "未知")
        sid = src.get("id", name)
        urls = src.get("urls", [])

        entry = {"id": sid, "name": name, "ok": False, "used_url": None, "error": None}
        if src.get("_auto"):
            entry["auto"] = True
            entry["via"] = src.get("_via")
        saved = False

        for url in urls:
            try:
                t0 = time.time()
                data, encrypted = fetch_config(url)
                fetch_ms = int((time.time() - t0) * 1000)
                out_path = os.path.join(OUTPUT_DIR, f"{sid}.json")
                if encrypted:
                    # 加密源：原样写回 hex 文本（TVBox 端解密），无法解析做体检
                    with open(out_path, "w", encoding="utf-8") as f:
                        f.write(data.strip())
                    entry["encrypted"] = True
                else:
                    data = absolutize_spider(data, url)
                    with open(out_path, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    _fill_health(entry, data, jar_health, l2_enabled)
                    entry["fetch_ms"] = fetch_ms
                    # 多仓配置：记下来用于子线展开与晋升
                    if isinstance(data.get("urls"), list) and data["urls"]:
                        multi_sources.append((sid, data))
                entry["ok"] = True
                entry["used_url"] = url
                entry["error"] = None
                if not encrypted:
                    entry["score"] = score_source(entry, data)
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
                        # 加密源缓存：hex 文本，直接沿用，无法解析做体检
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
                            entry["ok"] = True
                            entry["cached"] = True
                            entry["used_url"] = "(缓存)"
                            _fill_health(entry, cached, jar_health, l2_enabled)
                            entry["score"] = score_source(entry, cached)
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
        if isinstance(entry.get("score"), (int, float)):
            scored.append((entry["score"], sid, name, entry))
        status["sources"].append(entry)
        if src.get("_auto"):
            # 自动源只认"新鲜抓取成功"：走缓存/失败都算不健康，连续失败即淘汰
            auto_fresh[sid] = bool(entry.get("ok") and not entry.get("cached"))

        # 源之间稍作间隔，避免集中请求被限流
        time.sleep(SOURCE_INTERVAL)

    # ----- 自动源健康计数：成功续命，连续失败淘汰（采集/发现 3 次、子线晋升 5 次）-----
    dropped_auto = []
    for e in active_auto:
        sid = e["id"]
        fresh = auto_fresh.get(sid)
        if fresh:
            e["ok"] = int(e.get("ok") or 0) + 1
            e["fail"] = 0
            e["last_ok"] = today_str
            if e.get("via") == "promote":
                e["fail_streak"] = 0
        elif fresh is False:
            e["fail"] = int(e.get("fail") or 0) + 1
            if e.get("via") == "promote":
                e["fail_streak"] = int(e.get("fail_streak") or 0) + 1
            if e.get("via") in ("harvest", "discover") and int(e.get("fail") or 0) >= AUTO_PRUNE_FAILS:
                dropped_auto.append(e)
            elif e.get("via") == "promote" and int(e.get("fail_streak") or 0) >= PROMOTE_PRUNE_FAILS:
                dropped_auto.append(e)
    for e in dropped_auto:
        if e in auto_entries:
            auto_entries.remove(e)
        remove_auto_output(e.get("id"))
        print(f"[AUTO] 淘汰 {e.get('id')} {e.get('name')}（连续失败，已移出自动采源池）")

    # ----- 多仓子线展开与晋升：连续 PROMOTE_AFTER 轮可用 → 下一轮起作为顶层源抓取 -----
    if multi_sources:
        promote_known = _build_promote_known(cfg, auto_entries)
        expand_sub_lines(multi_sources, auto_entries, auto_ids, promote_known, today_str)
    save_auto_entries(auto_entries, now_str)
    auto_sub_n = write_auto_subscription(active_auto, cdn_base)
    print(f"[AUTO] 写出可直接使用的自动源订阅 config/auto.json（{auto_sub_n} 条）")

    # 生成多仓订阅文件（影视仓"订阅/多仓"格式）
    sub_path = os.path.join(OUTPUT_DIR, "多仓订阅.json")
    with open(sub_path, "w", encoding="utf-8") as f:
        json.dump({"urls": subscriptions}, f, ensure_ascii=False, indent=2)

    # 清理已下线的"聚合单仓"产物：大合并实测播放体验差（per-site jar 客户端支持不一、
    # 不同源的爬虫站混用同一全局 spider），改为推荐单源 + 多仓订阅
    legacy_merged = os.path.join(OUTPUT_DIR, "单仓聚合.json")
    if os.path.exists(legacy_merged):
        try:
            os.remove(legacy_merged)
            print("[CLEANUP] 已移除旧的大合并产物 单仓聚合.json")
        except OSError as e:
            print(f"[CLEANUP] 移除 单仓聚合.json 失败：{e}")

    # 生成 jar 健康检查报告（只记录可达性与体积，不存内容）
    jar_ok = sum(1 for v in jar_health.values() if v)
    jar_report = {
        "updated_at": now_str,
        "summary": {"total": len(jar_health), "ok": jar_ok, "dead": len(jar_health) - jar_ok},
        "jars": dict(sorted(jar_health.items())),
    }
    with open(JAR_HEALTH_FILE, "w", encoding="utf-8") as f:
        json.dump(jar_report, f, ensure_ascii=False, indent=2)

    # 生成推荐单源：优先自洽单仓（一个配置+一个jar配套），其次总分最高
    # output/best.json 直接写完整 TVBox 配置（可直接填客户端）；评分与候选元数据另存 best-meta.json
    scored.sort(key=lambda x: x[0], reverse=True)
    best = {
        "_说明": "推荐单源的评分、体检与候选元数据；可直接使用的完整配置见 output/best.json",
        "updated_at": now_str,
        "repo": repo,
    }
    best_id = None
    if scored:
        self_list = [x for x in scored if x[3].get("self_contained")]
        sc, b_sid, b_name, b_entry = self_list[0] if self_list else scored[0]
        best_id = b_sid
        best.update({
            "id": b_sid,
            "name": b_name,
            "url": f"{cdn_base}/{b_sid}.json",
            "score": sc,
            "self_contained": bool(b_entry.get("self_contained")),
            "jar": b_entry.get("jar"),
            "l2": b_entry.get("l2"),
            "candidates": [
                {
                    "id": s2,
                    "name": n2,
                    "score": c2,
                    "self_contained": bool(e2.get("self_contained")),
                    "url": f"{cdn_base}/{s2}.json",
                }
                for c2, s2, n2, e2 in scored[:5]
            ],
        })
    with open(BEST_META_FILE, "w", encoding="utf-8") as f:
        json.dump(best, f, ensure_ascii=False, indent=2)
        f.write("\n")

    best_cfg_path = os.path.join(OUTPUT_DIR, f"{best_id}.json") if best_id else None
    if best_cfg_path and os.path.exists(best_cfg_path):
        with open(best_cfg_path, "r", encoding="utf-8") as f:
            best_cfg_text = f.read()
        with open(BEST_FILE, "w", encoding="utf-8") as f:
            f.write(best_cfg_text)
    else:
        # 兜底：无推荐单仓时写出合法多仓订阅，保证 best.json 始终可直接用
        with open(BEST_FILE, "w", encoding="utf-8") as f:
            json.dump({"urls": subscriptions}, f, ensure_ascii=False, indent=2)
            f.write("\n")

    # 生成更新状态文件（时间取全部抓取完成之后）
    status["updated_at"] = datetime.datetime.now(tz).strftime("%Y-%m-%d %H:%M:%S")
    with open(os.path.join(OUTPUT_DIR, "status.json"), "w", encoding="utf-8") as f:
        json.dump(status, f, ensure_ascii=False, indent=2)

    # 写回缓存时间戳，随仓库提交，跨运行持久化
    save_cache_meta(cache_meta)

    # 生成 shields 徽章并更新 README 状态表
    total = len(run_sources)
    write_badge(ok_count, total)
    update_readme(status, ok_count, total)
    update_readme_health(best, jar_report, status)

    print("\n" + "=" * 50)
    print(f"本次更新：{ok_count}/{total} 个源成功")
    print(f"Jar 健康：{jar_ok}/{len(jar_health)} 可达")
    if scored:
        print(f"推荐单源：{best.get('id')} {best.get('name')}（评分 {best.get('score')}）")
    print(f"多仓订阅：{sub_path}")
    if ok_count == 0:
        print("没有任何源更新成功，返回非 0 退出码。")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
