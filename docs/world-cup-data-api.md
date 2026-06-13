# World Cup Match Data API — 前端调用指南

## 概述

世界杯详情页的"伤停 / 首发 / 战术"数据来自两个数据源：

| 数据 | 来源 | 覆盖范围 | 刷新策略 |
|------|------|---------|---------|
| **首发阵容** | ESPN（已确认）+ API-Football（增强） | 对所有比赛都可用（ESPN），今明两天有 API-Football 增强 | 24h 缓存，手动同步 |
| **战术/阵型** | ESPN + API-Football | 同上 | 同上 |
| **球员详细统计** | API-Football | 仅已完赛的比赛 | 24h 缓存 |
| **伤停** | 暂无可靠免费数据源 | — | 展示"未知" |

数据已在后端缓存（24 小时 TTL），前端无需关心缓存逻辑，直接调 API 即可。

---

## 一、首发阵容 & 战术（已内嵌在 match detail 中）

### 端点

```
GET /api/world-cup/matches/<match_id>
```

### 响应中的相关字段

```javascript
const res = await fetch(`/api/world-cup/matches/${event.id}`);
const json = await res.json();
const match = json.data.match;   // 注意：嵌套在 data.match 下

// 伤停 / 首发 / 战术 的摘要状态
const availability = match.availability;
// availability = {
//   home: { status: "未知", lineup: "已确认", tactics: "完整", items: [] },
//   away: { status: "未知", lineup: "暂无", tactics: "未知", items: [] }
// }
```

### 各字段可能的值

**`status`**（伤停）:
| 值 | 含义 |
|----|------|
| `"未知"` | 无伤停数据 |
| `"全员"` | 全队可出战 |
| `"伤停"` | 有伤员 |

**`lineup`**（首发）:
| 值 | 含义 |
|----|------|
| `"已确认"` | 确认的首发阵容已获取 |
| `"暂无"` | 比赛尚未公布首发（赛前 1 小时才公布） |

**`tactics`**（战术）:
| 值 | 含义 |
|----|------|
| `"完整"` | 阵型已获取 |
| `"部分"` | 仅有静态战术标签 |
| `"未知"` | 无战术数据 |

**`items`**（伤停明细）: 对象数组，目前为空（无伤停数据源）

### 前端显示代码（参考）

当前 `src/variant-d.jsx` 中 `WorldCupDatabaseHealth` 组件（约 1594 行）：
```jsx
{detail?.availability && (
  <div className="vd-wc-db-health-row">
    <span className="vd-wc-db-chip">
      伤停 {detail.availability.home?.status || '未知'} / {detail.availability.away?.status || '未知'}
    </span>
    <span className="vd-wc-db-chip">
      首发 {detail.availability.home?.lineup || '未知'} / {detail.availability.away?.lineup || '未知'}
    </span>
    <span className="vd-wc-db-chip">
      战术 {detail.availability.home?.tactics || '未知'} / {detail.availability.away?.tactics || '未知'}
    </span>
  </div>
)}
```

> 这些值已经是中文标签，直接显示即可，不需要再做映射。

---

## 二、球员详细统计（单独端点）

### 端点

```
GET /api/world-cup/matches/<match_id>/apifootball
```

### 响应格式

```json
{
  "data": {
    "matchId": "wc-760417",
    "apifootballFixtureId": 1489370,
    "status": "available",
    "playerStats": [
      {
        "teamId": 2384,
        "teamName": "USA",
        "playerId": 12345,
        "playerName": "Folarin Balogun",
        "position": "F",
        "number": 20,
        "minutes": 72,
        "rating": "9.2",
        "captain": false,
        "substitute": false,
        "stats": {
          "shots":    { "total": 4, "on": 3 },
          "goals":    { "total": 2, "conceded": 0, "assists": 1 },
          "passes":   { "total": 16, "accuracy": "10", "key": 2 },
          "tackles":  { "total": 1, "blocks": 0, "interceptions": 1 },
          "duels":    { "total": 10, "won": 5 },
          "dribbles": { "attempts": 3, "success": 1, "past": 1 },
          "fouls":    { "drawn": 4, "committed": 1 },
          "cards":    { "yellow": 0, "red": 0 },
          "penalty":  { "scored": 0, "missed": 0, "won": 0, "saved": 0 }
        }
      }
      // ... 每场比赛约 52 个球员（两队各 26 人）
    ]
  }
}
```

### `status` 可能的值

| 值 | 含义 |
|----|------|
| `"available"` | 有球员统计数据 |
| `"empty"` | 比赛尚未进行，无数据 |
| `"not_available"` | 找不到对应的 API-Football 比赛 |

### 9 个统计维度详解

每个球员的 `stats` 对象包含以下 9 个维度（维度可能为空对象 `{}`，表示该球员无此项数据，如 GK 无 `shots`）：

| 维度 | 英文字段 | 子字段 | 说明 |
|------|---------|--------|------|
| **射门** | `shots` | `total`（总射门）、`on`（射正） | 前锋/中场常用 |
| **进球** | `goals` | `total`（进球）、`conceded`（失球，仅 GK）、`assists`（助攻） | |
| **传球** | `passes` | `total`（总传球）、`accuracy`（成功次数，字符串）、`key`（关键传球） | |
| **抢断** | `tackles` | `total`（总抢断）、`blocks`（封堵）、`interceptions`（拦截） | 后卫/中场常用 |
| **对抗** | `duels` | `total`（总对抗）、`won`（成功） | |
| **过人** | `dribbles` | `attempts`（尝试）、`success`（成功）、`past`（被过） | |
| **犯规** | `fouls` | `drawn`（被侵犯）、`committed`（犯规） | |
| **牌** | `cards` | `yellow`（黄牌）、`red`（红牌） | |
| **点球** | `penalty` | `scored`（罚进）、`missed`（罚丢）、`won`（赢得）、`saved`（扑出，GK） | |

其他顶层字段：
- `position`: 位置简码（`"G"` 门将, `"D"` 后卫, `"M"` 中场, `"F"` 前锋）
- `minutes`: 出场分钟数
- `rating`: API-Football 的机器评分（字符串，如 `"9.2"`，最高 10）
- `captain`: 是否队长
- `substitute`: 是否替补出场

### 前端使用示例

```javascript
// 获取球员统计
async function loadPlayerStats(matchId) {
  const res = await fetch(`/api/world-cup/matches/${matchId}/apifootball`);
  const json = await res.json();
  const data = json.data;

  if (data.status !== 'available') {
    console.log('球员统计不可用:', data.status);
    return null;
  }

  // 按球队分组
  const byTeam = {};
  for (const p of data.playerStats) {
    (byTeam[p.teamName] ||= []).push(p);
  }

  // 按评分排序取最佳球员
  for (const [team, players] of Object.entries(byTeam)) {
    players.sort((a, b) => parseFloat(b.rating || 0) - parseFloat(a.rating || 0));
    console.log(`${team} 最佳: ${players[0].playerName} (${players[0].rating})`);
  }

  return byTeam;
}
```

---

## 三、缓存说明

### 前端不需要处理缓存

所有 API 响应已在后端缓存了 24 小时（磁盘缓存，位于 `cache/` 目录下）。相同参数重复请求会直接读缓存，不消耗 API 配额。

### 数据刷新

数据刷新通过后端同步触发，前端不需要关心：

```bash
# 手动同步首发+战术（ESPN 数据）
curl -X POST http://localhost:4311/api/world-cup/sync \
  -H 'Content-Type: application/json' \
  -d '{"scope":"lineups"}'

# 手动同步球员统计（API-Football 数据）
curl -X POST http://localhost:4311/api/world-cup/sync \
  -H 'Content-Type: application/json' \
  -d '{"scope":"apifootball","force":true}'
```

建议每天定时跑一次（cron），或在用户打开详情页时通过 `/api/world-cup/sync` 触发增量同步。

---

## 四、数据可用性时间线

以一场世界杯比赛为例：

| 时间 | 伤停 | 首发 | 战术 | 球员统计 |
|------|:--:|:--:|:--:|:--:|
| 赛前 24h+ | 未知 | 暂无 | 未知 | empty |
| 赛前 1h（公布首发） | 未知 | 已确认 | 完整 | empty |
| 比赛中 | 未知 | 已确认 | 完整 | available（实时更新） |
| 赛后 | 未知 | 已确认 | 完整 | available（最终数据） |

> "伤停"列始终为"未知"是因为目前没有可靠的免费伤停数据源。ESPN 和 API-Football 免费层均不提供世界杯伤停数据。
