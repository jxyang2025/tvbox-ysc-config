# 影视仓配置聚合仓库（TVBox Config Aggregator）

![配置状态](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fjxyang2025%2Ftvbox-ysc-config%2Fmain%2Foutput%2Fshield.json)
![更新频率](https://img.shields.io/badge/%E6%9B%B4%E6%96%B0-%E6%AF%8F%E5%A4%A9%202%20%E6%AC%A1-blue)

聚合 **肥猫、饭太硬、王二小、老刘备、小马、讴歌（欧歌）、4K小盒子、小盒子单仓、拾光多仓、挺好分享多仓** 等多个影视仓 / TVBox 单仓配置，通过 **GitHub Actions 定时自动更新**，并把结果直接提交回本仓库，供影视仓、TVBox、OK影视等软件随时拉取最新接口。

> 所有配置均来自互联网公开分享，版权归原作者所有；本仓库仅做聚合与镜像，仅供学习交流，请勿商用。

---

## 一、源可用性状态

### 🩺 体检面板与推荐单源

<!-- HEALTH_START -->
> 🩺 **体检面板** · 更新于 2027-01-02 05:18:27（北京时间）
>
> 抓取成功 **48/48** ｜ spider jar 可达 **32/38** ｜ L2 站点抽样 **20 个源**（62/71 通过 · 87%）｜ 自洽单仓 **26** 个 ｜ 自动源 **20/20**（发现 14 · 晋升 6）

**⭐ 推荐单源：自用（`wx02`）** — 评分 **110.0** ｜ 自洽单仓 ✅ ｜ jar ✅ 1.7MB ｜ L2 4/4（100%）

直接填入 TVBox / 影视仓配置地址：`https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/best.json`（当前 `wx02`，自动跟随评分更新；固定地址 `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/wx02.json`）

| 候选 | 配置源 | 评分 | 自洽 | 配置地址 |
| --- | --- | --- | --- | --- |
| ⭐ | 自用（`wx02`） | 110.0 | ✅ | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/wx02.json` |
| 2 | 心魔（`wx13`） | 110.0 | ✅ | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/wx13.json` |
| 3 | 心魔📚在线（`auto14`） | 110.0 | ✅ | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/auto14.json` |
| 4 | api（`auto05`） | 109.3 | ✅ | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/auto05.json` |
| 5 | XYQTVBox（`auto20`） | 104.8 | ✅ | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/auto20.json` |

**❌ spider jar 不可达（6）**：`http://550.3vcn.work/lib/fan.txt`、`http://home.jundie.top:81/jar/top98_1.jar`、`http://oss4liview.moji.com/thd_file/2026/12/31/6a22c7422ce04211a44f0d7e1dbc50b5.jpg`、`https://fs-im-kefu.7moor-fs1.com/29397395/4d2c3f00-7d4c-11e5-af15-41bf63ae4ea0/1707044072121/fan.txt`、`https://www.252035.xyz/p/pg.jar`、`https://www.252035.xyz/z/custom_spider.jar`

原始数据：[`best-meta.json`](output/best-meta.json) · [`jar_health.json`](output/jar_health.json) · [`status.json`](output/status.json)
<!-- HEALTH_END -->

### 📋 各源抓取状态

<!-- STATUS_START -->
> 🔄 最近更新：2027-01-02 05:18:27（北京时间） · 主源成功 **28/28** · 自动源 **20/20**

| 配置源 | 状态 | spider jar | 站点抽样 | 评分 | 使用地址 |
| --- | --- | --- | --- | --- | --- |
| 肥猫 | ✅ 成功 | ✅ 618KB | — | 86.3 | `http://肥猫.net/tv` |
| 王二小 | ✅ 成功 | ❌ 不可达 | — | 81.9 | `https://d.kstore.dev/download/9280/wex.json` |
| 老刘备 | ✅ 成功 | ✅ 670KB | 3/4（75%） | 92.5 | `https://raw.liucn.cc/box/m.json` |
| 小马 | ✅ 成功 | ✅ | 4/4（100%） | 103.5 | `https://szyyds.cn/tv/x.json` |
| 4K小盒子 | ✅ 成功 | ❌ 不可达 | 4/4（100%） | 95.3 | `http://xhztv.top/4k.json` |
| 小盒子单仓 | ✅ 成功 | ✅ 1.9MB | — | 82.0 | `http://xhztv.top/xhz` |
| 拾光多仓 | ✅ 成功 | — | — | 72.0 | `http://xmbjm.fh4u.org/dc.txt` |
| 挺好分享多仓 | ✅ 成功 | — | — | 66.0 | `http://ztha.top/TVBox/GYCK.json` |
| 🌟 饭太硬 | ✅ 成功 | ✅ 1.6MB | — | 86.9 | `https://cdn.521986.xyz/gh/qist/tvbox/master/fty.json` |
| 自用 | ✅ 成功 | ✅ 1.7MB | 4/4（100%） | 110.0 | `https://cdn.521986.xyz/gh/qist/tvbox/master/jsm.json` |
| 潇洒 | ✅ 成功 | ✅ 1.7MB | — | 92.0 | `https://cdn.521986.xyz/gh/qist/tvbox/master/xiaosa/api.json` |
| 真心 | 📦 缓存 | ❌ 不可达 | 3/4（75%） | 66.8 | 上次成功配置（本次更新未抓到，沿用缓存） |
| PG | 📦 缓存 | ❌ 不可达 | 1/1（100%） | 77.4 | 上次成功配置（本次更新未抓到，沿用缓存） |
| 宝盒 | ✅ 成功 | ✅ 855KB | — | 79.7 | `https://gh-proxy.com/https://raw.githubusercontent.com/guot55/yg/main/pg/bh.json` |
| 盒子迷 | ✅ 成功 | ✅ 2.3MB | — | 84.9 | `https://盒子迷.top/禁止贩卖` |
| ppinx | ✅ 成功 | — | — | 72.0 | `https://cdn.521986.xyz/gh/jxyang2025/tvbox-deps/main/ppinx.json` |
| 荐片 | ✅ 成功 | ✅ 1.3MB | 4/4（100%） | 103.6 | `https://tv.203511.xyz/0821.json` |
| 俊于 | ✅ 成功 | ❌ 不可达 | — | 74.4 | `http://home.jundie.top:81/top98.json` |
| 心魔 | ✅ 成功 | ✅ 1.1MB | 4/4（100%） | 110.0 | `https://cdn.521986.xyz/yw88075/tvbox/main/yw.json` |
| 菜妮丝 | ✅ 成功 | ✅ 1.2MB | 1/1（100%） | 103.7 | `https://0.wudaozhe.net/tvbox/菜妮丝.json` |
| 大肥猫 | ✅ 成功 | ✅ 618KB | — | 86.3 | `https://0.wudaozhe.net/tvbox/%E8%82%A5%E7%8C%AB.json` |
| 健康家用 | ✅ 成功 | ✅ 670KB | — | 88.4 | `https://gitlab.com/noimank/tvbox/-/raw/main/tvbox1.json` |
| 嗷呜 | ✅ 成功 | ✅ 22KB | — | 90.8 | `https://0.wudaozhe.net/tvbox/嗷呜.json` |
| 💨 南风 | 🔒 加密直通 | — | — | — | `https://cdn.521986.xyz/gh/yoursmile66/TVBox/main/XC.json` · TVBox 端解密 |
| 🐱 肥猫 | ✅ 成功 | ✅ 618KB | — | 86.3 | `https://cdn.521986.xyz/gh/jxyang2025/tvbox-ysc-config/main/output/feimao.json` |
| 独家 | ✅ 成功 | — | — | 72.9 | `https://jxyang2025.github.io/oktv/oktv-subscription.json` |
| 🌟自动 | ✅ 成功 | — | — | 72.0 | `https://box.521986.xyz/cfg?u=https%3A%2F%2Fcdn.521986.xyz%2Fjxyang2025%2Ftvbox-ysc-config%2Fmain%2Fconfig%2Fauto.json` |
| 自动 | ✅ 成功 | — | — | 72.0 | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/config/auto.json` |

**🆕 自动采源（20 个，机器维护于 `config/auto.json`，实测通过才收录、连续失败自动淘汰）**

| 配置源 | 来源 | 状态 | spider jar | 站点抽样 | 评分 | 使用地址 |
| --- | --- | --- | --- | --- | --- | --- |
| mino影视（`auto01`） | 自动发现 | ✅ 成功 | ✅ 1.1MB | 4/4（100%） | 100.0 | `https://raw.githubusercontent.com/mytv2026/ysc-config/main/doubao.json` |
| 001（`auto02`） | 自动发现 | ✅ 成功 | ✅ 776KB | 2/4（50%） | 85.0 | `https://ghproxy.net/https://raw.githubusercontent.com/maoystv/6/main/001.json` |
| tvbox（`auto03`） | 自动发现 | ✅ 成功 | ✅ 1.1MB | — | 87.5 | `https://gh-proxy.com/https://raw.githubusercontent.com/youhunwl/TVBox/master/tvbox.json` |
| js（`auto04`） | 自动发现 | ✅ 成功 | ✅ 2.6MB | — | 92.0 | `https://ghproxy.net/raw.githubusercontent.com/gaotianliuyun/gao/master/js.json` |
| api（`auto05`） | 自动发现 | ✅ 成功 | ✅ 1.1MB | 4/4（100%） | 109.3 | `https://raw.githubusercontent.com/chitue/dongliTV/main/api.json` |
| index（`auto06`） | 自动发现 | ✅ 成功 | ✅ 502KB | — | 76.8 | `https://android.lushunming.qzz.io/json/index.json` |
| jsm（`auto07`） | 自动发现 | ✅ 成功 | ✅ 1000KB | 4/4（100%） | 94.6 | `https://g.3344550.xyz/https://raw.githubusercontent.com/jigedos/1024/master/jsm.json` |
| js（`auto08`） | 自动发现 | ✅ 成功 | ✅ 156KB | — | 92.0 | `https://leezn.eu.org/TVBox/js.json` |
| wdjyys（`auto09`） | 自动发现 | ✅ 成功 | ❌ 不可达 | 4/4（100%） | 93.9 | `http://550.3vcn.work/wdjyys.json` |
| 000（`auto18`） | 自动发现 | ✅ 成功 | ✅ 776KB | 2/4（50%） | 85.0 | `https://raw.githubusercontent.com/maoystv/6/main/000.json` |
| aowu（`auto19`） | 自动发现 | ✅ 成功 | ✅ 22KB | — | 90.8 | `https://9763.kstore.vip/aowu.json` |
| XYQTVBox（`auto20`） | 自动发现 | ✅ 成功 | ✅ 482KB | 1/1（100%） | 104.8 | `https://raw.githubusercontent.com/xyq254245/xyqonlinerule/main/XYQTVBox.json` |
| py（`auto21`） | 自动发现 | ✅ 成功 | — | — | 74.3 | `https://raw.githubusercontent.com/UndCover/PyramidStore/main/py.json` |
| 111（`auto22`） | 聚合页采集 | ✅ 成功 | ✅ 1.1MB | — | 73.2 | `http://tv.nxog.top/m/111.php?ou=%E6%AC%A7%E6%AD%8C&mz=index2&xl=&jar=index2` |
| 🚀高天流云（`auto17`） | 子线晋升 | ✅ 成功 | ✅ 2.6MB | — | 92.0 | `https://gh-proxy.com/https://raw.githubusercontent.com/gaotianliuyun/gao/master/js.json` |
| SVIP📚在线（`auto10`） | 子线晋升 | ✅ 成功 | ✅ 1.8MB | 3/4（75%） | 102.5 | `https://gh-proxy.com/https://raw.githubusercontent.com/xmbjm/svip/refs/heads/main/svip.json` |
| VIP📚在线（`auto11`） | 子线晋升 | ✅ 成功 | ✅ | 3/4（75%） | 102.5 | `https://jiekou.netlify.app/svip.json` |
| 心魔📚在线（`auto14`） | 子线晋升 | ✅ 成功 | ✅ 1.1MB | 4/4（100%） | 110.0 | `https://gh-proxy.com/raw.githubusercontent.com/yw88075/tvbox/main/yw.json` |
| Clun📚在线（`auto13`） | 子线晋升 | ✅ 成功 | ✅ 4.5MB | 3/4（75%） | 102.5 | `https://clun.top/box.json` |
| 挺好📚在线（`auto15`） | 子线晋升 | ✅ 成功 | ✅ 1.3MB | — | 86.2 | `https://ztha.top/TVBox/thdjk.json` |
<!-- STATUS_END -->

## 二、仓库结构

```
tvbox-ysc-config/
├── .github/workflows/update.yml   # GitHub Actions 自动更新工作流
├── config/sources.json            # 人工 / Worker 维护的配置源列表（主地址 + 备用地址），可自行增删改
├── config/discovery.json          # 自动采源配置：聚合页清单、索引页清单、搜索关键词
├── config/auto.json               # 自动源多仓订阅（可直接填 TVBox / Worker，脚本自动生成）
├── config/auto-pool.json          # 自动采源池状态（机器维护：聚合页采集 / 自动发现 / 子线晋升）
├── scripts/update.py              # 核心更新脚本（采源→下载→校验→体检→评分→落盘→更新状态）
├── output/                        # 更新产物（由脚本自动生成并提交）
│   ├── 多仓订阅.json               # 多仓聚合订阅（推荐，App 内可切换各源）
│   ├── best.json                  # 推荐单源完整配置（直接可用，自动跟随评分更新）
│   ├── best-meta.json             # 推荐单源评分、体检与候选元数据（README 面板用）
│   ├── jar_health.json            # 各源 spider jar 可达性检查报告
│   ├── shield.json                # shields.io 状态徽章数据
│   ├── status.json                # 各源更新状态（含 jar / 抽样 / 评分，机器可读）
│   ├── feimao.json / fantaiying.json / ...  # 各源独立配置
│   └── ...
├── requirements.txt
└── README.md
```

## 三、在影视仓 / TVBox 中使用

部署完成后，把下面任一地址填入 App 的「设置 → 配置地址」：

| 类型 | 地址 | 说明 |
| --- | --- | --- |
| **多仓订阅（推荐）** | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/多仓订阅.json` | App 内可在各源之间切换 |
| **推荐单源** | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/output/best.json` | 直接可用：按自洽性与实测评分自动挑出的单仓完整配置（评分见 `best-meta.json`） |
| **自动源订阅** | `https://cdn.521986.xyz/jxyang2025/tvbox-ysc-config/main/config/auto.json` | 直接可用：自动发现的真实源多仓订阅（状态池见 `config/auto-pool.json`） |
| 单仓 · 肥猫 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/feimao.json` | 单独使用某一个源 |
| 单仓 · 饭太硬 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/fantaiying.json` | |
| 单仓 · 王二小 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/wangerxiao.json` | |
| 单仓 · 老刘备 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/laoliubei.json` | |
| 单仓 · 小马 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/xiaoma.json` | |
| 单仓 · 4K小盒子 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/4k.json` | |
| 单仓 · 小盒子单仓 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/xiaohezi.json` | |
| 单仓 · 拾光多仓 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/shiguang.json` | |
| 单仓 · 挺好分享多仓 | `https://raw.githubusercontent.com/jxyang2025/tvbox-ysc-config/main/output/tinghao.json` | |

> 多仓订阅与单仓文件里的地址由脚本根据 `GITHUB_REPOSITORY` 环境变量自动生成。若国内直连 raw.githubusercontent.com 慢，可套一层 `ghproxy` / `gh-proxy` 等加速前缀。

## 四、自动更新机制

- 推送后，GitHub 自动识别 `.github/workflows/update.yml`。
- 默认每天 **02:00 和 14:00（UTC，即北京时间 10:00 和 22:00）** 自动更新一次。
- 也可在 **Actions → Auto Update TVBox Configs → Run workflow** 手动触发。
- 更新结果自动提交回 `main` 分支，README 状态表与徽章同步刷新。
- 工作流使用内置 `GITHUB_TOKEN`，无需配置任何密钥。

## 五、自定义配置源

编辑 `config/sources.json` 即可增删配置源或更换地址：

```json
{
  "id": "mysource",
  "name": "我的源",
  "urls": [
    "https://example.com/tv",
    "https://backup.example.com/tv"
  ]
}
```

- `id`：输出文件名（建议英文小写）。
- `name`：在多仓订阅与状态表中展示的名字。
- `urls`：依次尝试的地址列表，第一个成功的会被使用；可按"主地址在前、备用在后"排列。
- 修改后推送到 `main` 分支即会自动触发一次更新。
- 每次更新会先从自建 Worker 的 `https://box.521986.xyz/sub?all=1` 拉取订阅清单，以它为准同步 `wxNN` 源：新 URL 追加为 `wxNN`，Worker 里已删除的 `wxNN` 源也会自动移除。原有 10 个上游源和手动添加的源**永不被动**。本仓库 `output/` 的自引用地址会被忽略，避免双向同步形成循环。
- 可通过环境变量控制：`WORKER_SUB_URL` 改同步地址（设为 `0` / `false` / `none` 可整体关闭）；`WORKER_SYNC_DELETE=0` 只加不删（关闭自动删除）。为防止 Worker 故障导致误删，清单少于 5 条或单次删除超过 wx 源一半时会自动跳过删除。

## 六、本地手动更新（可选）

```bash
pip install -r requirements.txt
REPO=jxyang2025/tvbox-ysc-config python scripts/update.py
```

## 七、自动采源（聚合页 / 自动发现 / 子线晋升）

借鉴 [tvbox-hub](https://github.com/guxia66898/tvbox-hub) 的采源思路，脚本在每轮更新前会自动寻找新源。**采源池状态存放在 `config/auto-pool.json`，产出可直接使用的自动源订阅 `config/auto.json`，绝不改动人工 / Worker 维护的 `config/sources.json`**；只有实测解析通过的单仓才会入库，坏了会自动淘汰。

| 通道 | 做什么 | 来源配置 |
| --- | --- | --- |
| ① 聚合页采集 `harvest` | 抓聚合页 HTML/Markdown，正则抽 URL + 线路关键词过滤（每页 ≤60 条） | `config/discovery.json` 的 `aggregator_pages` |
| ② 自动发现 `discover` | 索引页 README 抽链接；Codeberg 公开搜索；GitHub 搜索 + jsDelivr 文件树（需 `GITHUB_TOKEN`） | `index_pages` / `queries` |
| ③ 子线晋升 `promote` | 展开 `sources.json` 里多仓源的子线，连续 3 轮可用才「转正」为自动源 | 自动（来自多仓 `urls`） |

**入库与淘汰规则**

- 采集 / 发现候选用 `probe_config` 实测（抓取 + 解析），必须是带 `sites` 的单仓配置才收录；每轮最多收录 8 个、同时启用最多 20 个自动源（`autoNN`）。
- 采集 / 发现源连续失败 **3** 次淘汰；子线连续可用 **3** 轮晋升、晋升后连续失败 **5** 轮淘汰；淘汰时同步删除其 `output/autoNN.json`。
- 多仓子线实测通过率会记录在 `config/auto-pool.json`（`ok_streak` / `fail_streak`），未晋升的只是候选，不会出现在订阅里。
- 已有源、自引用 `output/` 地址、本机/内网地址都会被判重过滤，不会重复收录。
- 自动源通过验证后和普通源一起抓取、体检、评分，进入 `多仓订阅.json`、`best.json`，在 README 里单独成表（`🆕 自动采源`）。

**开关（环境变量）**

| 变量 | 默认 | 作用 |
| --- | --- | --- |
| `AUTO_SOURCES` | 开 | 设为 `0` 一键关闭整个自动采源 |
| `HARVEST` | 开 | 关闭聚合页采集：`HARVEST=0` |
| `DISCOVER` | 开 | 关闭索引页/Codeberg/GitHub 发现：`DISCOVER=0` |
| `PROMOTE` | 开 | 关闭子线晋升：`PROMOTE=0` |
| `GITHUB_TOKEN` | Actions 自动注入 | 供 GitHub 搜索通道使用，本地跑不设则跳过该通道 |

> 想加新的聚合页或索引页，改 `config/discovery.json` 即可，推送到 `main` 会自动触发一次更新。不想让某个自动源继续用：从 `config/auto-pool.json` 里删掉对应条目即可。

## 八、脚本特性

- **自动采源（聚合页 / 自动发现 / 子线晋升）**：每轮先从聚合页、索引页、Codeberg/GitHub 搜索里实测收集新源，并把多仓里连续可用的子线晋升为正式自动源；状态写在隔离的 `config/auto-pool.json`，产出可直接使用的 `config/auto.json`，实测通过才收录、连续失败自动淘汰（详见上一节）。
- **Worker 订阅自动同步**：以 Worker 清单为准管理 `wxNN` 源——新增缺失、删除已消失，其他源不动；过滤自引用地址防循环；Worker 不可用或清单异常时跳过删除，不影响抓取；源数量上限 60。
- **中文域名自动转 punycode**：`饭太硬.com` → `xn--sss604efuw.com`，避免 DNS 解析失败。
- **hex 加密源直通**：纯 hex 且解码后带 `$#...#$` 魔数头的配置（如肥猫、南风）不再被误判为"非 TVBox 配置"；判为在线后原样透传 hex 文本到 `output/<id>.json`，由 TVBox 端解密，且不参与站点抽样/评分。状态表显示 `🔒 加密直通`。
- **多地址回退**：每个源按顺序尝试主/备用地址，单个地址失败不影响其他源。
- **智能重试**：仅对超时、连接错误、空响应等瞬态问题退避重试；4xx/5xx 等确定性失败直接跳过。
- **兼容多仓订阅**：既支持单仓（含 sites 字段），也支持多仓订阅（顶层 urls 数组）格式。
- **反爬兼容**：使用简洁 UA（部分接口对完整浏览器 UA 下发挑战页），自动剔除 JSON 内嵌的 `//` 注释，兼容未转义控制字符。
- **spider jar 可达性检查**：每个源解析出 `spider` 的可下载地址（去 `;md5;` 后缀、支持 `img+` 前缀），只读前 2KB 探测是否可达，结果写入 `output/jar_health.json` 并在状态表标出 `✅/❌`。解决"配置能下但 jar 404 导致首页空白"的隐蔽故障。
- **L2 站点抽样**：对每个单仓源挑最多 4 个 type 0/1（CMS API）站点并发探测 `ac=videolist`，算出抽样通过率与平均耗时，写进 `status.json`；`L2_SAMPLE=0` 可关闭省时间。
- **评分与推荐单源**：`40 基础 + L2 通过率×30（未抽样给中性 12）+ 速度≤20 + 站点数≤10 + 自洽加分 10`，按分排序（优先选"自洽单仓"：有全局 spider、≥90% 的 type:3 站点不带自有 jar、jar 可达且 >20KB），写出直接可用的 `output/best.json` 完整配置，评分与前 5 候选存 `output/best-meta.json`。
- **不再做大合并**：已下线 `单仓聚合.json`。实测大合并把不同源的爬虫站混用同一个全局 spider（1600+ 站点里 90% 的 type:3 站点没有自己的 jar），且 per-site `jar` 并非所有客户端都支持，播放体验远差于单一自洽源；改为「多仓订阅 + 推荐单源」。
- **状态可视化**：每次更新自动刷新 README 的**体检面板**（jar 可达率、L2 抽样通过率、推荐单源与候选 Top5、失效 jar 清单）、各源状态表与 shields.io 徽章。
- **部分成功可用**：只要有一个源成功就产出可用订阅，失败源记录在 `status.json` 与 README 状态表。
- **缓存 TTL**：源全部地址失败时允许沿用上次缓存，但缓存超过 **7 天**（或无成功时间戳）即判定失效、不再顶替，避免源停服后永远显示"缓存成功"的僵尸源。最后成功日期保存在 `output/.cache-meta.json` 并随仓库提交（GitHub Actions 每次全新 checkout，不能用文件 mtime 判断年龄）。设环境变量 `CACHE_TTL_DAYS=0` 可关闭此机制、退回缓存永久有效。

## 九、常见问题

- **某个源一直失败？** 大部分源做了地区/频率限制，GitHub Actions 与本地网络环境不同，可能某个环境能访问、另一个不能。脚本会按 `urls` 顺序自动尝试所有备用地址，只把成功的写入。
- **自动提交会不会死循环？** 不会。push 触发只监听 `config/`、`scripts/`、`requirements.txt` 的变更，自动提交只改 `output/` 与 README 状态区，不会再次触发。

## 十、免责声明

本项目仅用于学习、测试与个人使用；聚合的接口资源来自互联网公开分享，版权归原作者所有。若涉及侵权，请联系删除相应内容。
