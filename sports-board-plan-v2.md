# SportsBoard 项目启动计划 v2

> 修订版。核心改进：ESPN 数据源前置验证、依赖管理、缓存策略、前后端契约明确化。

---

## 0. 前置验证（编码前必做）

### 0.1 ESPN 未公开 API 验证
ESPN 网站是 React 渲染的，HTML 抓取不可行。但 ESPN 有一个内部 JSON API 历史上稳定可用：

```bash
# NBA 2026-06-07 赛程
curl -s "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20260607" | python3 -m json.tool | head -80

# MLB
curl -s "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard?dates=20260607" | python3 -m json.tool | head -40

# NHL
curl -s "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard?dates=20260607" | python3 -m json.tool | head -40
```

**验证标准**：返回 JSON，包含 `events[]` 数组，每个 event 有 `competitions[].competitors[]`（含 score、team）、`status.type.name`（STATUS_SCHEDULED / STATUS_IN_PROGRESS / STATUS_FINAL）。

如果 ESPN API 不可用（403 / 空响应 / 结构变更），则降级方案：
- NBA: `data.nba.com` 未公开 API
- MLB: `statsapi.mlb.com` 公开 API（更稳定）
- NHL: `api-web.nhle.com` 公开 API
- 网球: `sports.core.api.espn.com`（如果 ESPN 主 API 可用）

### 0.2 F1 数据源验证
```bash
# F1Calendar.com (静态 JSON)
curl -s "https://f1calendar.com/zh/calendar/2026.json" | python3 -m json.tool 2>/dev/null || echo "--- fallback ---"
# GitHub sportstimes/f1 仓库（静态 JSON 文件）
curl -s "https://raw.githubusercontent.com/sportstimes/f1/refs/heads/main/f1-2026.json" 2>/dev/null | python3 -m json.tool | head -30
```

**验证标准**：至少一个源返回有效赛历 JSON。

### 0.3 前端文件完整性检查
```bash
# 检查 variant-d.jsx 括号是否闭合
cd /Users/jimmymacmini/workspace/sandbox/sports-kanban/designs/sports-kanban
node -e "
const fs = require('fs');
const src = fs.readFileSync('variant-d.jsx', 'utf-8');
// 统计 JSX 括号平衡
const openParen = (src.match(/{/g) || []).length;
const closeParen = (src.match(/}/g) || []).length;
const openBracket = (src.match(/\(/g) || []).length;
const closeBracket = (src.match(/\)/g) || []).length;
console.log('Braces: {', openParen, '} :', closeParen, openParen === closeParen ? 'OK' : 'MISMATCH!');
console.log('Parens: (', openBracket, '):', closeBracket, openBracket === closeBracket ? 'OK' : 'MISMATCH!');
"
```

---

## 1. 项目架构

```
sports-board/
├── server.py              # Flask 入口 + API 路由 + 静态文件
├── sports_sources.py      # 数据拉取、缓存、归一化
├── requirements.txt       # Python 依赖
├── README.md
├── .gitignore
├── cache/                 # 缓存文件目录（gitignore）
│   ├── schedule_2026-06-07.json
│   └── f1_calendar_2026.json
└── public/                # 前端静态文件
    ├── index.html         # 入口 HTML
    ├── app.jsx            # 挂载入口（从 sandbox 迁移）
    ├── metadata.jsx       # SPORTS + TEAMS 元数据（从 data.jsx 拆出）
    ├── variant-d.jsx      # 主组件（从 sandbox 迁移）
    ├── variant-d.css      # 主样式
    └── theme.css          # 主题变量
```

**设计决策**：
- `variant-c.jsx` **不迁移** — 只用 variant-d 作为当前版本。如需保留，放在 `_archive/` 或留在 sandbox 不动。
- `data.jsx` **拆分为 metadata.jsx + 删除 mock 数据** — SPORTS 和 TEAMS 常量保留用于前端渲染卡片，EVENTS 和 DAYS 删除。
- Flask 选型：内置静态文件服务 + 路由简单 + 生态成熟。FastAPI 在这个规模上 overkill。
- 不用 Vite/npm — 继续 CDN React + Babel standalone。

---

## 2. 技术选型

| 层 | 选型 | 理由 |
|---|------|------|
| Web 框架 | Flask 3.x | 静态文件 + 路由，一行 `send_from_directory` 搞定 |
| HTTP 客户端 | `httpx` | requests 的现代替代，支持 async，超时控制好 |
| HTML 解析 | `beautifulsoup4` | 仅在 ESPN API 不可用时做 fallback 解析 |
| 缓存 | JSON 文件 + TTL | 零依赖，`cache/` 目录下按日期命名 |
| 时区 | `zoneinfo` (Python 3.9+ 内置) | 无需 pytz |
| 前端 | React 18 CDN + Babel standalone | 保持现有方案 |

### requirements.txt
```
flask>=3.0
httpx>=0.27
beautifulsoup4>=4.12
lxml>=5.0
```

---

## 3. API 设计

### `GET /api/schedule`

**Query Parameters：**

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `start` | string | 今天的 YYYY-MM-DD | 起始日期 |
| `days` | int | 3 | 拉取天数（1-7） |
| `tz` | string | `Asia/Shanghai` | 时区 |
| `sports` | string | `nba,mlb,wc,tennis,f1,nhl` | 逗号分隔 |

**成功响应 (200)：**
```json
{
  "generatedAt": "2026-06-07T23:30:00+08:00",
  "timezone": "Asia/Shanghai",
  "days": 3,
  "sources": {
    "nba": { "source": "espn-api", "status": "ok", "fetchedAt": "..." },
    "mlb": { "source": "espn-api", "status": "ok", "fetchedAt": "..." },
    "f1": { "source": "f1calendar", "status": "ok", "fetchedAt": "..." }
  },
  "warnings": [],
  "events": [
    {
      "id": "nba-4012345",
      "sport": "nba",
      "stage": "常规赛",
      "status": "upcoming",          // upcoming | live | final
      "startTime": "2026-06-08T10:30:00+08:00",
      "homeTeam": {
        "code": "BOS",
        "name": "Celtics",
        "city": "Boston",
        "record": "58-24",
        "score": null
      },
      "awayTeam": {
        "code": "OKC",
        "name": "Thunder",
        "city": "Oklahoma City",
        "record": "61-21",
        "score": null
      },
      "venue": "TD Garden · Boston",
      "broadcast": ["ESPN", "ABC"],
      "clock": null,
      "period": null
    }
  ]
}
```

**错误响应（非 2xx）：**
```json
{
  "error": true,
  "message": "所有数据源请求失败",
  "httpStatus": 502,
  "details": {
    "nba": "timeout after 10s",
    "mlb": "timeout after 10s"
  },
  "retryAfterMs": 30000
}
```

### `GET /` — 主页，serve `public/index.html`
### `GET /sports-kanban/` — 302 redirect 到 `/`
### `GET /health` — `{ "status": "ok" }`

---

## 4. 数据源实现细节

### 4.1 ESPN API 通用模式

```
Base URL: https://site.api.espn.com/apis/site/v2/sports/{sport}/{league}/scoreboard

Sport/League 映射:
  NBA:     basketball/nba
  MLB:     baseball/mlb
  NHL:     hockey/nhl
  WC:      soccer/fifa.world（可能不同，需验证）
  Tennis:  tennis/atp 或 tennis/wta（需验证具体 endpoint）

Query: ?dates=YYYYMMDD
```

**ESPN 状态码 → 我们的状态：**
```
STATUS_SCHEDULED       → upcoming
STATUS_IN_PROGRESS     → live
STATUS_FINAL           → final
STATUS_HALFTIME        → live
STATUS_END_OF_PERIOD   → live
```

**competitors[] 结构：**
```json
{
  "homeAway": "home",
  "score": "105",
  "team": {
    "abbreviation": "BOS",
    "displayName": "Boston Celtics",
    "location": "Boston"
  },
  "records": [{ "summary": "58-24" }]
}
```

### 4.2 F1 数据源

主源：GitHub `sportstimes/f1` — 静态 JSON，版本化，稳定。
```python
F1_CALENDAR_URL = "https://raw.githubusercontent.com/sportstimes/f1/refs/heads/main/f1-2026.json"
```

响应结构（是 F1Calendar 的标准格式）：
```json
{
  "races": [
    {
      "name": "Canadian Grand Prix",
      "circuit": "Circuit Gilles Villeneuve",
      "sessions": {
        "fp1": "2026-06-12T14:30:00-04:00",
        "fp2": "2026-06-12T18:00:00-04:00",
        "fp3": "2026-06-13T13:30:00-04:00",
        "qualifying": "2026-06-13T17:00:00-04:00",
        "gp": "2026-06-14T14:00:00-04:00"
      }
    }
  ]
}
```

F1Calendar.com 作为 fallback。

### 4.3 缓存策略

```python
CACHE_TTL = {
    "live":     30,    # 有 LIVE 赛事时 30 秒有效
    "upcoming": 300,   # 纯 upcoming 时 5 分钟有效
    "f1_calendar": 3600 * 6,  # F1 赛历 6 小时有效
}
```

**stale cache 降级规则：**
- ESPN 请求超时/非 2xx → 如果缓存文件存在且 `age < CACHE_GRACE_PERIOD`（10 分钟），返回缓存数据 + 在 `warnings` 中标注 `stale`
- 超过宽限期 → 返回 502
- 缓存文件不存在 → 返回 502

---

## 5. 前端改造

### 5.1 文件变更清单

| 文件 | 操作 | 说明 |
|------|------|------|
| `index.html` | 迁移 + 修改 | `<script src="data.jsx">` → `<script src="metadata.jsx">` |
| `app.jsx` | 迁移 | 不变，仍渲染 `<VariantD />` |
| `variant-d.jsx` | 迁移 + 改造 | 将 EVENTS/DAYS 从 window 全局读改为 fetch API |
| `variant-d.css` | 迁移 | 不变 |
| `theme.css` | 迁移 | 不变 |
| `data.jsx` | **删除**，新建 `metadata.jsx` | 只保留 SPORTS + TEAMS，删除 EVENTS + DAYS |
| `variant-c.jsx` | 不迁移 | 留 sandbox 里做参考 |

### 5.2 前端数据加载改造

在 `variant-d.jsx` 的 `VariantD` 组件中：

```jsx
const VariantD = function VariantD() {
  // 新增状态
  const [scheduleData, setScheduleData] = React.useState(null);  // API 返回的完整数据
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState(null);
  const [lastFetchAt, setLastFetchAt] = React.useState(null);

  // 替代原来的 DAYS / EVENTS 全局变量
  const days = scheduleData?.days || [];
  const eventsByDay = scheduleData?.eventsByDay || {};

  // 数据拉取
  const fetchSchedule = React.useCallback(async () => {
    try {
      setLoading(true);
      setError(null);
      const resp = await fetch('/api/schedule?days=3');
      if (!resp.ok) {
        const detail = await resp.json().catch(() => ({}));
        throw new Error(detail.message || `HTTP ${resp.status}`);
      }
      const data = await resp.json();
      setScheduleData(data);
      setLastFetchAt(new Date().toISOString());
    } catch (err) {
      setError({ message: err.message, httpStatus: err.httpStatus, time: new Date().toISOString() });
    } finally {
      setLoading(false);
    }
  }, []);

  // 轮询
  React.useEffect(() => {
    fetchSchedule();
    const hasLive = /* 检查 scheduleData 中是否有 live 事件 */;
    const interval = hasLive ? 60_000 : 300_000;
    const timer = setInterval(fetchSchedule, interval);
    return () => clearInterval(timer);
  }, [scheduleData?.hasLive]);

  // --- 错误面板 ---
  if (error) {
    return <ErrorPanel error={error} onRetry={fetchSchedule} lastFetchAt={lastFetchAt} />;
  }

  // --- 加载态 ---
  if (loading && !scheduleData) {
    return <LoadingSkeleton />;
  }

  // --- 正常渲染（原有逻辑，但数据源改为 scheduleData） ---
  // ...
};
```

### 5.3 错误面板设计

```jsx
function ErrorPanel({ error, onRetry, lastFetchAt }) {
  return (
    <div className="vd-error-root">
      <div className="vd-error-card">
        <div className="vd-error-icon">⚠️</div>
        <h2 className="vd-error-title">无法加载赛事数据</h2>
        <p className="vd-error-reason">{error.message}</p>
        <div className="vd-error-meta">
          <span>HTTP {error.httpStatus || '—'}</span>
          <span>·</span>
          <span>{new Date(error.time).toLocaleTimeString('zh-CN')}</span>
          {lastFetchAt && <span>· 上次成功: {new Date(lastFetchAt).toLocaleTimeString('zh-CN')}</span>}
        </div>
        <button className="vd-error-retry" onClick={onRetry}>
          重试
        </button>
      </div>
    </div>
  );
}
```

---

## 6. 后端实现要点

### 6.1 server.py 骨架

```python
import os
from flask import Flask, send_from_directory, request, jsonify, redirect

app = Flask(__name__, static_folder="public", static_url_path="")

# --- 静态文件路由 ---
@app.route("/")
def index():
    return send_from_directory("public", "index.html")

@app.route("/sports-kanban/")
def legacy_redirect():
    return redirect("/", code=302)

@app.route("/<path:filename>")
def static_files(filename):
    return send_from_directory("public", filename)

# --- API ---
@app.route("/api/schedule")
def api_schedule():
    from sports_sources import fetch_schedule
    start = request.args.get("start")  # YYYY-MM-DD or None for today
    days = int(request.args.get("days", 3))
    tz = request.args.get("tz", "Asia/Shanghai")
    sports = request.args.get("sports", "nba,mlb,wc,tennis,f1,nhl").split(",")
    # ... 参数校验 ...
    result = fetch_schedule(start=start, days=days, timezone=tz, sports=sports)
    if result.get("error"):
        return jsonify(result), result.get("httpStatus", 502)
    return jsonify(result)

@app.route("/health")
def health():
    return jsonify({"status": "ok"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 4311))
    app.run(host="0.0.0.0", port=port, debug=True)
```

### 6.2 sports_sources.py 骨架

```python
# 按数据源拆分模块函数
# - fetch_espn_schedule(sport, date, tz) -> list[Event]
# - fetch_f1_schedule(start_date, end_date, tz) -> list[Event]
# - normalize_espn_event(raw, sport, tz) -> Event dict
# - cache_get(key) / cache_set(key, data, ttl)
# - fetch_schedule(start, days, timezone, sports) -> API response dict
```

### 6.3 时区转换逻辑

```python
from zoneinfo import ZoneInfo
from datetime import datetime, timezone as dt_timezone

def to_shanghai(utc_str: str) -> str:
    """将 ESPN 返回的 UTC ISO 字符串转为 Asia/Shanghai 时间戳"""
    dt = datetime.fromisoformat(utc_str.replace("Z", "+00:00"))
    dt_shanghai = dt.astimezone(ZoneInfo("Asia/Shanghai"))
    return dt_shanghai.isoformat()
```

---

## 7. Test Plan

### 7.1 后端验证

```bash
# 1. 服务器启动
python3 server.py
# 预期: * Running on http://0.0.0.0:4311

# 2. 健康检查
curl http://localhost:4311/health
# 预期: {"status":"ok"}

# 3. API 正常响应
curl -s "http://localhost:4311/api/schedule?days=1" | python3 -m json.tool | head -60
# 预期: JSON 包含 generatedAt, sources, events

# 4. 时区验证
# 检查所有事件的 startTime 都是 +08:00 时区

# 5. 状态映射验证
# ESPN STATUS_SCHEDULED → upcoming
# ESPN STATUS_IN_PROGRESS → live
# ESPN STATUS_FINAL → final

# 6. 错误响应
# 断网后 curl /api/schedule，预期返回 502 + error JSON
```

### 7.2 前端验证

```bash
# 打开浏览器访问:
open http://localhost:4311/

# 检查点:
# - 首页渲染所有运动和日期 tab
# - 筛选功能正常
# - Hero Card / Event Card 数据来自 API
# - 没有 mock 数据残留
# - /sports-kanban/ 自动跳转到 /
# - LIVE 事件有轮询动画
# - 停止 server 后刷新页面，显示错误面板（非 mock 数据）
# - 移动端视口 (375px) 布局正常
```

---

## 8. Git 工作流

```bash
cd /Users/jimmymacmini/workspace/sports-board

# 1. 初始化
git init
git add .gitignore
git commit -m "chore: initialize sports-board project"

# 2. 迁移前端
#    - 从 sandbox 复制 public/ 文件
#    - data.jsx 拆为 metadata.jsx（只保留 SPORTS + TEAMS）
#    - variant-d.jsx 暂时不做 API 改造
#    - 修改 index.html 的 script 引用
git add public/
git commit -m "feat: migrate static sports kanban frontend"

# 3. 后端骨架
#    - server.py（Flask + 静态文件 + 空 API stub）
#    - requirements.txt
git add server.py requirements.txt
git commit -m "feat: add flask api server with static file serving"

# 4. 数据源接入
#    - sports_sources.py（ESPN + F1Calendar + 缓存）
#    - server.py 接入真实 API
git add sports_sources.py server.py
git commit -m "feat: connect live sports schedule sources"

# 5. 前端接入 API
#    - variant-d.jsx 改为 fetch /api/schedule
#    - 移除对 EVENTS/DAYS 全局变量的依赖
#    - 加载态、错误态、轮询
git add public/
git commit -m "feat: load schedule data from backend with error handling"

# 6. 文档与收尾
#    - README.md
#    - 清理 sandbox 残留引用
git add README.md
git commit -m "docs: add setup and verification guide"
```

---

## 9. 前置假设和约束

| 事项 | 决定 |
|------|------|
| 构建工具 | CDN React + Babel standalone（不引入 Vite/npm） |
| 数据库 | 无，JSON 文件缓存 |
| 鉴权 | 无，本地 only |
| 付费 API | 不引入 |
| 世界杯（WC） | 如果 ESPN 没有 FIFA World Cup 的 endpoint，用独立抓取或暂时跳过 |
| 网球 | ESPN 网球 API 需确认具体 endpoint（atp/wta 分开还是统一） |
| macOS 兼容 | 开发在 macOS，`python3` / `pip3` 命令 |
| 浏览器兼容 | 仅现代浏览器（Chrome/Safari/Firefox 最近 2 年版本） |

---

## 10. 执行顺序

```
Step 0: 前置验证 (ESPN API + F1Calendar + 文件完整性)     ← 先做！
Step 1: 创建 .gitignore，git init，初始 commit
Step 2: 迁移前端 + 拆分 metadata.jsx
Step 3: 安装 Python 依赖 + server.py 骨架（只 serve 静态文件）
Step 4: 实现 sports_sources.py（ESPN 拉取 + 归一化 + 缓存）
Step 5: server.py 接入真实 API 路由
Step 6: variant-d.jsx 改造（fetch API，移除 mock 依赖）
Step 7: 错误面板 + 轮询 + 全面测试
Step 8: README + 清理
```

---

## 11. 风险清单

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| ESPN API 不可用 | 中 | 高（项目无法启动） | Step 0 前置验证；准备 MLB/NHL 官方 API fallback |
| variant-d.jsx 末尾乱码导致功能缺失 | 中 | 中 | Step 0 括号平衡检查；从 git/sandbox 历史恢复 |
| F1Calendar 数据格式变更 | 低 | 低 | sportstimes/f1 GitHub 仓库更稳定 |
| 网球 ESPN endpoint 不可用 | 中 | 中 | 降级为仅支持四大满贯赛事 |
| 世界杯 2026 数据 ESPN 覆盖不全 | 中 | 低 | 小组赛前 ESPN 一定有 endpoint |
| Flask 服务在生产环境下 debug=True | 低 | 低 | 本地使用 OK |

---

## 附录 A：文件改动速查表

| 文件 | 操作 | 行数估计 |
|------|------|----------|
| `.gitignore` | 新建 | 15 |
| `requirements.txt` | 新建 | 5 |
| `README.md` | 新建 | 50 |
| `server.py` | 新建 | ~80 |
| `sports_sources.py` | 新建 | ~300 |
| `public/index.html` | 从 sandbox 迁移 + 改 script 引用 | 33 |
| `public/app.jsx` | 从 sandbox 迁移 | 12 |
| `public/metadata.jsx` | 从 data.jsx 拆出（仅 SPORTS+TEAMS） | ~200 |
| `public/variant-d.jsx` | 从 sandbox 迁移 + API 改造 | ~900 |
| `public/variant-d.css` | 从 sandbox 迁移 | 1676 |
| `public/theme.css` | 从 sandbox 迁移 | 224 |

> 总计新建代码：~450 行 Python + HTML/JSX/CSS 迁移为主

---

## 附录 B：为什么不用 Node.js / Deno / Go / Rust

- **Node.js 后端**：需要 npm 项目结构、Express/Koa 等框架、package.json，与当前 "没有构建工具链" 的轻量定位不匹配。且 ESPN 爬虫在 Python 生态中更成熟。
- **Go/Rust**：性能 overkill，标准库 HTTP 客户端不够丰富，无必要复杂度。
- **Python Flask**：最小认知负担。Python 3.11 已安装在系统，Anaconda 环境就绪。整个后端代码 ~400 行，无需类型系统开销。
