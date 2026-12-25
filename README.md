# 上海保租房 + 人才公寓监控与报表

监控上海两个官方房源平台，跟踪项目新增、下架、改名、在线/可租套数变化和供应预告，并通过企业微信 / Server酱推送提醒；同时提供公开在线报表、智能找房、房源明细、月度报告和管理后台。

- 公开报表：https://lease.tfworks.cn/
- 月度报告：https://lease.tfworks.cn/monthly
- 运行环境：阿里云服务器 `/opt/ssb-monitor`，systemd 常驻，Nginx 443 反向代理
- 代码仓库：`TJiangF/Notify_Bot`，线上以 `main` 分支为准

---

## 一、整体框图

```mermaid
flowchart TD
  subgraph SRC["外部数据源"]
    SSB["随申办<br/>getProjectList / getNotice / getProjectList_qnaj"]
    PD["明珠在线<br/>getProjectAndHouse.html"]
    AMAP["高德地图<br/>地理编码 / 路线 / POI"]
  end

  subgraph MON["ssb-monitor.service"]
    SCH["调度器<br/>08:00–21:00 每5分钟抓取<br/>21:00–08:00 每10分钟只保活"]
    FETCH["抓取与鉴权<br/>SSB Cookie + PD remember-me"]
    DIFF["状态对比 / 变动推送<br/>ssb_state.json"]
    REPORT["报表写入<br/>白天每30分钟: current.json<br/>12:00: 当日快照 YYYY-MM-DD.json"]
  end

  subgraph DATA["数据层 /opt/ssb-monitor/data"]
    STATE[("ssb_state.json")]
    CUR[("current.json")]
    SNAP[("YYYY-MM-DD.json")]
    CACHE[("地铁 / 坐标 / 户型 / 图片缓存")]
    USER[("users.json / comments.json / visits / usage")]
    MONTH[("monthly.html / monthly_pages / monthly_map.png")]
  end

  WEB["ssb-web<br/>FastAPI + report.py + 登录/管理/API"]
  NGINX["Nginx 443<br/>lease.tfworks.cn"]
  BROWSER["浏览器 / 微信用户"]
  PUSH["企业微信群机器人 / Server酱"]

  SSB -->|Cookie| FETCH
  PD -->|自动登录| FETCH
  AMAP --> CACHE

  SCH --> FETCH
  FETCH --> DIFF
  DIFF --> STATE
  DIFF --> PUSH
  SCH --> REPORT
  REPORT --> CUR
  REPORT --> SNAP
  FETCH --> STATE

  CUR --> WEB
  SNAP --> WEB
  CACHE --> WEB
  USER --> WEB
  MONTH --> WEB
  WEB --> NGINX
  NGINX --> BROWSER
```

一句话理解：

1. `ssb-monitor` 按排期抓取两个数据源，始终做状态对比和必要的推送；**白天每 30 分钟写一次公开报表，夜间只保活不写报表**。
2. 每次成功写入 `current.json` 时，页面展示最新数据；12:00 抓取成功时额外保存当天日快照。
3. `ssb-web` 读取 `current.json`、所有日快照和缓存，生成公开报表、历史房源明细、智能找房和月度页面。
4. 用户通过 Nginx 访问；未登录只能看概要，房源详情、图片、评论等需要登录。

---

## 二、核心功能

| 功能 | 最新实现 |
|---|---|
| 数据源 | 随申办（全市）+ 明珠在线（浦东） |
| 抓取/保活 | 白天 08:00–21:00 每 5 分钟；夜间 21:00–08:00 每 10 分钟 |
| 夜间策略 | 只抓取保活和状态对比，**不更新公开报表** |
| 公开报表写入 | 白天每 30 分钟一次（`:00` / `:30`，08:00–20:30） |
| 日快照 | 每天 12:00，且随申办抓取成功时写入 `data/YYYY-MM-DD.json` |
| 公开主页刷新 | 每 30 分钟自动刷新（`SSB_REFRESH_SEC=1800`） |
| 报表失败降级 | 抓取失败沿用上一次有效数据，并标记 `stale`，页面显示提示 |
| 智能找房 | 高德地图、地址搜索、按来源/地铁筛选、附近房源、路线跳转 |
| 房源明细 | 随申办/明珠在线默认各显示 5 条，可展开全部，支持搜索与筛选 |
| 历史房源 | 合并所有日快照和当前数据；已下架/删除项目保留最后信息和标签 |
| 改名/下架标签 | `已改名`（显示原名称）、`已下架/删除`（显示最后快照日期） |
| 变动明细 | 新增、下架、增加、减少、改名；房源名可点击跳转并展开房源明细 |
| 地址 | 所有房源地址可点击，跳转高德地图搜索 |
| 月度报告 | `/monthly` 页面、静态地图 `/monthly/map.png`、A4 7 页 `/monthly/a4/...` |
| 推送 | 企业微信群机器人 + 可选 Server酱；夜间静默时段 00:00–08:00 |
| 用户系统 | 注册、登录、忘记密码重置、收藏/对比、个人推送配置 |
| 管理后台 | 隐藏路径 + 管理员密码；访问统计、接口用量、查询策略、用户分页管理（10/页） |
| 地铁信息 | 2.5km 半径缓存；`ssb-metro.timer` 项目集合变化时增量补查 |

---

## 三、调度与报表生成策略

### 1. 抓取排期（北京时间）

| 时段 | 抓取间隔 | 说明 |
|---|---|---|
| 08:00–21:00 | 5 分钟 | 全量抓取；同一轮数据用于报表、变动检测和推送 |
| 21:00–次日 08:00 | 10 分钟 | **只保活/状态对比**，不写公开报表 |

配置在 `/opt/ssb-monitor/config.json`：

```json
{
  "day_start": 8,
  "day_end": 21,
  "day_step": 5,
  "night_step": 10,
  "report_step": 30
}
```

### 2. 公开报表写入

- 仅在白天且 `分钟 % 30 == 0` 时触发报表写入，即 08:00、08:30、……、20:30。
- 写入文件：`data/current.json`。
- 夜间不更新 `current.json`，但保活抓取仍会执行。
- 如果某一轮随申办失败，已到报表时间时仍会写 `current.json`，其中随申办沿用上一次有效数据，并设置 `stale.ssb=true`。
- 页面读取 `current.json` 时自行显示失效提示。

### 3. 日快照

- `data/YYYY-MM-DD.json` 只在每天 **12:00** 这一轮报表写入，且随申办抓取成功时生成。
- 日快照用于：
  - 选择“当前 vs 基线”的对比；
  - 月度报告；
  - 合并历史房源（下架项目保留）；
  - 页面默认基线和趋势。
- 如果 12:00 随申办失效，则当天不会自动生成日快照；可恢复后手动补一份，否则之后历史中会缺失该日快照。

### 4. 公开页面刷新

- 页面 `<meta http-equiv="refresh" content="1800">`，每 30 分钟自动刷新。
- 页面加载的是 `current.json` 和所有 `20*.json` 日快照，不会因为刷新额外调用随申办接口。
- 默认对比基线是“昨天”的日快照；如果昨天缺失，则使用当前日期之前最近的一份快照。

---

## 四、数据源与鉴权

### 1. 随申办（SSB）

- 主接口：`POST https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getProjectList`
- 供应预告：`POST https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getNotice`
- 青年安居：`POST https://zwdt.sh.gov.cn/smzy/shspacelife/bzf/getProjectList_qnaj`
- 鉴权：请求头 Cookie 必须包含 `SESSION=...` 和 `shspace_auth_token=...`
- 关键字段：`projectId`、`projectName`、`onlineFlatNum`、`rentLow/rentHigh`、`address`、`districtName`、`metro` 等。

**随申办无法自动登录**，Cookie 需要从微信随申办小程序抓取后写入服务器：

1. Mac 启动 mitmproxy（当前有本地代理 `127.0.0.1:7897` 时）：

   ```bash
   mitmproxy -m upstream:http://127.0.0.1:7897 -p 8080
   ```

2. Mac 系统代理 HTTP/HTTPS 设为 `127.0.0.1:8080`。
3. 微信打开「随申办」小程序 → 保租房页面 → 下拉刷新。
4. mitmproxy 按 `f` 过滤 `~u bzf`，找到 `getProjectList` 请求。
5. 选中请求 → `Enter` → `w` 保存 flow，例如 `/Users/tf/ssb.flow`。
6. 转文本并提取 Cookie：

   ```bash
   python3 /Users/tf/.ssb-dev/dump_flow.py /Users/tf/ssb.flow
   grep -i '^Cookie:' /Users/tf/ssb.flow.txt
   ```

7. 复制整段 Cookie，保存为 `/tmp/ssb_cookie.txt`，上传到服务器并更新 `/opt/ssb-monitor/env.sysd` 中的 `SSB_COOKIE=`，然后：

   ```bash
   systemctl restart ssb-monitor
   ```

当前线上只使用 **一个随申办账号**：`SSB_COOKIE2=` 为空。代码仍保留双账号自动切换能力，有备用账号时可以再填 `SSB_COOKIE2`。

### 2. 明珠在线（PD）

- 接口：`POST https://pdrcgy.pudong.gov.cn/api/rcaj/fwcx/getProjectAndHouse.html`
- 需要登录和 `x-csrf-token`。
- 自动登录流程：登录页取 CSRF → `/captcha.jpg` 验证码识别（ddddocr）→ RSA 加密密码 → `POST /login?z=1`（带 `remember-me=true`）。
- 登录成功得到 `remember-me`，加密后保存在 `ssb_state.json`（密钥 `PD_ENC_KEY`）。
- 会话失效时自动重新登录，一般无需人工处理；只有账号密码变更才需要更新 `PD_USER` / `PD_PASS`。

### 3. 高德地图与地铁

- 智能找房使用高德 JS API；地址搜索、附近房源和高德路线通过 `/api/geosuggest`、`/api/nearby` 等接口。
- 地铁信息由 `ssb_metro_build.py` 生成，查询半径 **2.5km**，缓存在 `data/ssb_metro.json` 和 `data/metro_station_lines.json`。
- `ssb-metro.timer` 每 10 分钟执行 `--on-change`，项目集合变化时增量处理；全量补线路可使用 `--fill-missing`。
- 受高德每日/QPS 限额影响，尚未补查的项目地铁字段显示 `—`，不会误显示“附近没有地铁”。

---

## 五、公开报表页面

页面结构（从上到下）：

1. **概览**：随申办项目数、在线房源数、明珠项目数、可租套数、供应预告数量，以及相对基线变化。
2. **智能找房**：高德地图；支持来源筛选（随申办/明珠在线）、地铁线路筛选、地址搜索、附近房源、全选、高德路线。未登录时地图锁定。
3. **房源明细**：
   - 随申办、明珠在线默认各显示 **5 条**，按钮可展开全部 / 收起至 5 条；
   - 支持项目名搜索、租金区间、类型、户型、行政区、地铁、状态等筛选；
   - 合并全部历史快照，保留所有出现过的项目；
   - 已改名显示 `已改名` + 原名称；
   - 已下架/删除显示 `已下架/删除` + 最后快照日期，套数显示“最后在线/最后可租”；
   - 每条房源地址可点击，跳转高德地图搜索该房源；
   - 详情（户型、图片、评论等）仅登录后展示。
4. **变动明细**：当前 vs 基线的 新增 / 下架 / 增加 / 减少 / 改名；房源名可点击，自动清空筛选、展开全部并定位到房源明细中的该房源。
5. **随申办·供应预告**：按源数据展示，不按日期过滤。
6. **随申办·按行政区**、**明珠在线·按行政区**：项目数、在线/可租套数、新增、下架、变化。
7. **逐日趋势**：最近 30 天随申办项目数/在线房源、明珠项目数/可租套数。

### 历史房源合并规则

`report.build_history(snaps, cur)` 每次请求时合并：

- 所有日快照 `data/YYYY-MM-DD.json`；
- 当前 `data/current.json`。

同一 `id` 记录首次出现、最后出现、所有历史名称，最终输出：

- 当前存在且无曾用名：正常；
- 当前存在但有曾用名：`hist_status=renamed`，标签 `已改名`；
- 当前不存在：`hist_status=gone`，保留最后一次快照记录，标签 `已下架/删除`，并显示最后快照日期。

---

## 六、用户系统与权限

- **注册**：邮箱 + 密码，每个 IP 每天限注册 1 个账号；注册页有防爬提示。
- **登录**：`/login`；已登录访问登录页会跳转到 `/account`。
- **忘记密码**：`/forgot`；输入注册邮箱和新密码即可重置，无需邮箱验证码；同一 IP 每天最多尝试 5 次。
- **登录后可见**：
  - 房源详情；
  - 户型图片、明珠户型图；
  - 评论；
  - 智能找房地图；
  - 对比/收藏数据与个人推送设置。
- **评论**：`/api/comments`、`/api/comment` 需登录；图片上传到 `data/uploads/`。
- **对比/收藏**：`/api/favorites`、`/api/favorite`，按用户保存；`localStorage` 也保留本地对比清单。
- **管理后台**：`SSB_ADMIN_PATH` 指定隐藏路径，密码为 `SSB_ADMIN_PASSWORD`；支持访问统计、近 7 天接口用量、查询策略、用户分页（每页 10 个）、用户推送/关键字设置。
- **管理员配置**：写入 `/opt/ssb-monitor/config.json`，监控在下一轮抓取时读取。

---

## 七、月度报告与 A4 页面

- `monthly_report.py`：生成月度页面 HTML 和静态地图 PNG。
  - 页面地址：`/monthly`
  - 静态地图：`/monthly/map.png`
  - 地图使用烘焙好的标记点 PNG（蓝/橙/红标记），不再是前端叠加 HTML 点。
- `monthly_pages.py`：生成 A4 竖版 7 页 HTML，随申办新增按行政区分组展示。
  - 访问：`/monthly/a4/1.html` … `/monthly/a4/7.html`
  - PNG：`/monthly/a4/1.png` … `/monthly/a4/7.png`
  - 打包：`/monthly/a4/a4.zip`
- 月度页面和 A4 页面不是自动报表调度的一部分，需要按需手动运行脚本生成并上传/同步产物。

---

## 八、目录与数据文件

```text
/opt/ssb-monitor/
├── ssb_monitor.py          # 抓取、保活、状态对比、推送、报表写入
├── web.py                  # FastAPI：首页、月度、登录、管理、API
├── report.py               # 主报表 HTML、历史合并、筛选/地图/明细
├── monthly_report.py       # 月度页面
├── monthly_pages.py        # A4 月报 7 页
├── users.py                # 用户账号、密码、收藏、推送、限流
├── ssb_metro_build.py      # 地铁 2.5km 缓存构建
├── house_coords_build.py   # 全量房源坐标缓存
├── doortypes.py            # 户型图抓取
├── geocode.py              # 地址/地铁地理编码
├── config.py               # 配置默认值
├── env.sysd                # systemd 实际环境变量（不提交仓库）
├── env.sh                  # 手动执行用环境变量（不提交仓库）
├── config.json             # 运行时策略与推送配置
└── data/
    ├── current.json        # 最新报表数据
    ├── YYYY-MM-DD.json     # 每日快照（12:00）
    ├── ssb_state.json      # 随申办/明珠状态、PD remember-me
    ├── sb_account.json     # 随申办账号可用状态
    ├── ssb_metro.json      # 地铁缓存
    ├── metro_station_lines.json
    ├── house_coords.json   # 智能找房坐标缓存
    ├── pd_hxt.json         # 明珠户型图索引
    ├── pdphoto/            # 明珠户型图片
    ├── users.json          # 用户账号
    ├── comments.json       # 评论
    ├── uploads/            # 评论图片
    ├── visits.json / usage.json / usage_pd.json
    ├── monthly.html / monthly_map.png
    └── monthly_pages/      # A4 HTML / PNG / zip
```

---

## 九、部署与运维

### 1. systemd 服务

| 单元 | 作用 |
|---|---|
| `ssb-monitor.service` | 常驻监控；按排期抓取、保活、推送、写报表 |
| `ssb-web.service` | FastAPI Web 服务，监听 `127.0.0.1:8000`，由 Nginx 443 反代 |
| `ssb-metro.timer` / `ssb-metro.service` | 每 10 分钟检查项目集合变化并补地铁缓存 |
| `ssb-sync.timer` / `ssb-sync.service` | 定时从 GitHub `main` 拉取代码；有新提交时复制 `.py` 并重启服务 |

Nginx 只开放公网 `22/80/443/ICMP`，不新增公网应用端口；新应用通过 Nginx 443 反代。

### 2. 代码更新

- 本地开发分支：`dev`
- 线上分支：`main`
- 更新流程：

```bash
git add <files>
git commit -m "..."
git push origin dev
git push origin dev:main
```

服务器 `ssb-sync.timer` 拉取 `main` 后自动同步并重启；也可以手动执行：

```bash
/opt/ssb-monitor/sync.sh
systemctl restart ssb-monitor ssb-web
```

### 3. 关键环境变量

| 变量 | 说明 |
|---|---|
| `SSB_COOKIE` | 随申办当前使用 Cookie |
| `SSB_COOKIE2` | 随申办备用 Cookie；当前为空 |
| `PD_USER` / `PD_PASS` | 明珠在线账号密码 |
| `PD_ENC_KEY` | 明珠 remember-me 加密密钥 |
| `SSB_STATE` | 状态文件路径 |
| `SSB_REFRESH_SEC` | 公开报表页面自动刷新秒数，当前 `1800` |
| `WECOM_WEBHOOK` / `SERVERCHAN_SENDKEY` | 推送渠道 |
| `SSB_ADMIN_PASSWORD` / `SSB_ADMIN_PATH` | 管理后台密码和隐藏路径 |
| `SSB_WEB_SECRET` | Session 签名密钥 |
| `GEO_DAILY_LIMIT` | 地址/地理编码每日限额 |
| `HX_PHOTO_COOKIE` | 户型图抓取辅助 Cookie |

实际文件位于 `/opt/ssb-monitor/env.sysd`（systemd）和 `/opt/ssb-monitor/env.sh`（手动执行）。不要在仓库或聊天中明文提交 Cookie / 密码。

### 4. 随申办 Cookie 失效处理

查看状态：

```bash
cat /opt/ssb-monitor/data/sb_account.json
tail -40 /opt/ssb-monitor/monitor.log
```

如果 `ok` 中当前账号为 `false`：

1. 重新抓取随申办 Cookie（见第四节）；
2. 更新 `env.sysd` / `env.sh` 的 `SSB_COOKIE`；
3. 保持 `SSB_COOKIE2=` 为空（单账号模式）；
4. `systemctl restart ssb-monitor`；
5. 等下一轮 5 分钟抓取后确认 `ok` 为 `true`。

### 5. 保活说明

- 白天抓取频率高（每 5 分钟），天然完成保活。
- 夜间 21:00–08:00 每 10 分钟抓取一次，仅用于保持会话和状态对比，不写公开报表。
- 随申办没有自动登录，Cookie 被平台强制过期后必须手动更新；保活不能无限续期。
- 明珠在线使用自动登录 + remember-me，不依赖随申办 Cookie。

---

## 十、本地测试

```bash
cd /Users/tf/.ssb-dev
python3 ssb_monitor.py --once      # 需先加载 env.sh / 设置环境变量
python3 report.py                  # 生成 report.html（使用 data/ 快照）
python3 monthly_report.py
python3 monthly_pages.py
```

依赖：`requirements.txt`；明珠验证码识别需要 `ddddocr`，PD 加密需要 `cryptography`。
