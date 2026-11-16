## Local Data Policy

- Local SportsBoard runs must use real provider data. Do not add reusable demo
  schedules or fixture caches under `data/`, `cache/`, or project docs.
- Test-only synthetic payloads may live inside test code.

## 架构 / 文件地图

- `server.py` — Flask 入口与全部路由：`/`（赛程页）、`/standings`（排名页）、
  `/f1`（F1 赛季页）、`/sports-kanban/`（302 → `/`）、`/health`、
  `/api/schedule`、`/api/live-score-stream`、`/api/match-detail`、`/api/standings`、`/api/f1/season`、
  `/api/logo/<sport>/<abbr>.png`、`dist/` 静态文件。启动时拉起队标预热线程
  （测试进程自动跳过）。
- `sports_sources.py` — ESPN/F1 赛程抓取与归一化（`outcome`/`winner`/`past`/
  `today`）、按天缓存、查询日期窗口、重试等。
- `schedule_response_cache.py` — `/api/schedule` 整包响应缓存（stale-while-
  revalidate）与 TTL 策略。
- `live_scores.py` — NBA 当日低延迟 scoreboard worker、按比赛状态发布和
  `/api/live-score-stream` 的 SSE 数据源。
- `match_details.py` — `/api/match-detail`：NBA 球员 boxscore/球队 totals/
  leaders（ESPN summary），网球球员资料与生涯数据（ESPN core）。
- `standings.py` — `/api/standings`：NBA 东西部排名，赛季年份自动判定 + 上赛季
  回退，按 `playoffSeed` 排序。
- `f1_results.py` — `/api/f1/season`（赛季周末/赛果概览 + 车手/车队积分榜）与
  `match-detail?sport=f1`（练习/排位/冲刺/正赛完整分类：ESPN core event +
  每车 statistics/status；final 结果落盘 `cache/f1_results/` 30 天）。
- `logo_cache.py` — 队标同源代理：磁盘缓存、原子写、并发锁、启动预热
  （nba/nhl）。
- F1 赛道图：`/api/f1/circuit/<circuitId>.svg`（ESPN core circuit diagrams 的
  SVG，落盘 `cache/f1_circuits/`，一年 immutable）。
- `cache_store.py` / `cache_maintenance.py` — JSON 缓存读写与 7 天清理（只扫
  `cache/` 根目录文件，不递归，因此 `cache/logos/` 不受影响）。
- `src/` — Vite + React 前端：
  - `main.jsx` 按 `window.location.pathname` 分发：`/standings` → `standings.jsx`，
    其余 → `variant-d.jsx`。
  - `variant-d.jsx` 赛程看板（日期条/筛选/hero/卡片/列表/详情弹窗触发）。
  - `standings.jsx` 排名页（300s 轮询）。
  - `f1.jsx` F1 赛季页（25 站列表 / session chips / 冠军领奖台 / 积分榜，600s 轮询）。
  - `detail-panel.jsx` 详情弹窗（NBA 球员数据、网球资料、F1 赛果表与赛前/进行中状态）。
  - `shared-helpers.jsx` 展示/格式化 helper 与 `cachedLogoUrl`（队标转
    `/api/logo/...`）。
  - `theme.css` / `variant-d.css` 像素工坊设计令牌与全部组件样式。
    `variant-d.css` 末尾第 16 节是「阅读性提升」覆盖层（字号 / 行距 / 触控
    尺寸 / 手机断点），调整默认字号和移动端排版先改这里。
  - `assets/fonts/` Fusion Pixel 字体（含 OFL 许可证，必须随仓库保留）。
- `tests/` — 离线 unittest（140+ 个，合成 payload，不触网）。
- `data/`、`cache/`、`instance/`、`dist/`、`.venv/` 等均在 `.gitignore`。

## 开发约定

- 所有外部数据只走公开 JSON API（ESPN scoreboard/summary/core/standings），
  不做 HTML 页面抓取；新增数据需求先找官方/公开 JSON 接口。
- 前端路由只按 pathname 分发，新增页面在 `main.jsx` 加分支；页面样式只改 CSS
  （`theme.css` / `variant-d.css`），JSX 里避免写死颜色。
- 主题 / 视觉：像素工坊令牌集中在 `theme.css`，默认浅色（`data-theme="light"`）；
  深色为同色系深棕。新组件沿用现有 CSS 变量，不加渐变/blur/圆角。
- 数据契约变更（事件字段、detail/standings payload、缓存结构）必须同步 bump
  对应 `*_CACHE_VERSION`，并更新 README 的 API 段与测试。
- 队标缓存路径 `cache/logos/{sport}/{abbr}.png`：生产是 `/var/lib/sports-board/
  cache` 的软链，部署不清空；本地清空只会触发重新预热，不要把它提交进 git。
- 本地 macOS 若有 SOCKS 代理，httpx 会在 `no_proxy` 的 `[::1]` 上报错；起
  Python 服务用 `env -u no_proxy -u NO_PROXY PORT=...`。
- 前端本地联调：Flask 4320 + `BACKEND_PORT=4320 npm run dev`。

## 验证

```bash
cd ~/workspace/sports-board
.venv/bin/python -m py_compile server.py sports_sources.py schedule_response_cache.py \
  live_scores.py cache_maintenance.py cache_store.py match_details.py standings.py logo_cache.py f1_results.py
.venv/bin/python -m unittest discover -s tests   # 140+ tests
npm run build

env -u no_proxy -u NO_PROXY PORT=4321 .venv/bin/python server.py &
curl -s http://127.0.0.1:4321/health
curl -s "http://127.0.0.1:4321/api/schedule?days=7&past=3&view=dashboard" | head -c 300
curl -s "http://127.0.0.1:4321/api/schedule?start=2026-11-05&days=1" | head -c 300
curl -s "http://127.0.0.1:4321/api/standings?sport=nba" | head -c 300
curl -s "http://127.0.0.1:4321/api/f1/season?year=2026" | head -c 300
curl -s "http://127.0.0.1:4321/api/match-detail?sport=f1&id=f1-600057427-race" | head -c 300
curl -sI "http://127.0.0.1:4321/api/logo/nba/phi.png"
```

手工/截图验收要点：`/` 7 个日期 tab 默认今天、昨天能看赛果、walkover 显示
「不战而胜/W/O」；`/standings` 西部左/东部右、两联盟各 15 行、分区线与图例；
`/f1` 25 站、session chips 可打开赛果、积分榜；详情弹窗 NBA 球员表/网球资料/
F1 分类表；队标请求全部走 `/api/logo`；浅深主题、390px 无横向溢出；控制台无
报错。运动列表只有 NBA / 网球 / F1（MLB 已移除，不要再加回来）。

## Production Deploy

Canonical deployment assets and credentials live in the private `ops-hub`
repository under `deploy/sports-board/` and `secrets/secrets.age`.

Never hand-edit `/opt/sports-board/.env` on the production VM and never commit a
credential value to this repository.

## 运维登记

- ops-hub 登记名：`sports-board`（`~/ops-hub/portfolio.yaml`，查看用 `ops info sports-board`）
- ops-hub 运维说明：[`~/ops-hub/deploy/sports-board/SOURCE.md`](/Users/jimmymacmini/ops-hub/deploy/sports-board/SOURCE.md)
- 本仓库负责构建、部署步骤和服务内部结构；ops-hub 负责部署在哪台机器、域名、探活和上线/退役记录。两边互相指路，不复制对方的内容。
- 改了部署方式、服务名、端口、域名或数据路径后，同步更新上面的 ops-hub 登记和说明，再在 ops-hub 里运行 `ops docs` 检查。
