# World Cup Match Data API — 前端调用指南

## 概述

世界杯详情页和 AI 比分预测现在优先使用数据库里的通用 `squadReference` 球员池。`squadReference` 不是首发预测，也不是确认首发；它只是给模型和前端一个赛前可用的核心球员池参考。

API-Football 相关能力仍保留为 legacy/可选增强，但不再作为赛前预测的主要依赖。后续新增功能应优先使用公开可核验页面、ESPN 已有数据或其他更稳定来源。

| 数据 | 当前主要来源 | 覆盖范围 | 刷新策略 | 说明 |
|------|-------------|---------|---------|------|
| **球员池 `squadReference`** | 公开可核验 squad 页面；历史已入库的 API-Football snapshot 可继续读 | 48 队全覆盖 | 2 个月缓存，手动同步 | 用于赛前 AI prompt 的阵容参考，不代表首发 |
| **确认首发** | ESPN | 已公布首发的比赛 | 手动同步/短缓存 | 通常赛前约 1 小时才有 |
| **战术/阵型** | ESPN；少量 legacy API-Football 增强 | 有阵容数据的比赛 | 手动同步/短缓存 | 无数据时显示未知 |
| **球员详细统计** | legacy API-Football endpoint | 仅部分已赛/进行中比赛 | 24h 缓存 | 正在逐步弃用，前端必须容错 |
| **伤停** | 暂无可靠免费数据源 | — | — | 展示未知 |

前端通常只需要调用 match detail。除非明确要看 legacy 球员技术统计，不要为了赛前预测调用 API-Football 专用端点。

---

## 一、Match Detail

### 端点

```http
GET /api/world-cup/matches/<match_id>
```

响应主体中，比赛对象位于 `data.match`。

```javascript
const res = await fetch(`/api/world-cup/matches/${event.id}`);
const json = await res.json();
const match = json.data.match;
```

### `availability`

`availability` 是伤停、确认首发、战术状态的摘要。

```javascript
const availability = match.availability;
// {
//   home: { status: "未知", lineup: "已确认", tactics: "完整", items: [] },
//   away: { status: "未知", lineup: "暂无", tactics: "未知", items: [] }
// }
```

**`status`**（伤停）:

| 值 | 含义 |
|----|------|
| `"未知"` | 无伤停数据 |
| `"全员"` | 全队可出战 |
| `"伤停"` | 有伤员 |

**`lineup`**（确认首发）:

| 值 | 含义 |
|----|------|
| `"已确认"` | 确认的首发阵容已获取 |
| `"暂无"` | 比赛尚未公布首发 |

**`tactics`**（战术/阵型）:

| 值 | 含义 |
|----|------|
| `"完整"` | 阵型已获取 |
| `"部分"` | 仅有静态战术标签 |
| `"未知"` | 无战术数据 |

`items` 是伤停明细数组。目前没有可靠伤停源时通常为空。

### `squadReference`

`squadReference` 是赛前预测最重要的阵容参考字段。它会同时给出主队和客队的球员池。

```javascript
const squadReference = match.squadReference;
// {
//   home: {
//     status: "fresh",
//     provider: "wikipedia",
//     providerTeamName: "England",
//     playerCount: 26,
//     corePlayerPool: [
//       { playerId: "wiki:...", displayName: "Jordan Pickford", position: "Goalkeeper", number: 1, age: 32 },
//       { playerId: "wiki:...", displayName: "Harry Kane", position: "Attacker", number: 9, age: 32 }
//     ],
//     positions: {
//       Goalkeeper: ["Jordan Pickford"],
//       Attacker: ["Harry Kane"]
//     },
//     fetchedAt: "2026-06-13T00:00:00+00:00",
//     expiresAt: "2026-08-12T00:00:00+00:00",
//     confidence: "medium",
//     usageNote: "squadReference is a squad/player pool from the recorded provider, not a projected or confirmed starting XI.",
//     source: {
//       provider: "wikipedia",
//       retrievalMethod: "reviewed_public_page",
//       sourceUrl: "https://en.wikipedia.org/wiki/England_national_football_team"
//     }
//   },
//   away: { ... }
// }
```

`status` 可能的值：

| 值 | 含义 |
|----|------|
| `"fresh"` | 可直接使用 |
| `"stale"` | 已超过缓存 TTL，只能作为弱参考 |
| `"unavailable"` | 该队暂未同步球员池 |

前端展示建议：

- 可以显示 `playerCount`、`provider`、`fetchedAt`，帮助用户理解数据来源和新鲜度。
- 不要把 `corePlayerPool` 写成“预计首发”。
- AI prompt 可以使用 `corePlayerPool` 和 `positions` 判断球队人员结构，但不能据此声称某人一定首发。

---

## 二、公开球员池同步

### 推荐同步 scope

```bash
curl -X POST http://localhost:4311/api/world-cup/sync \
  -H 'Content-Type: application/json' \
  -d '{"scope":"public_squads","force":true}'
```

`public_squads` 会从公开可核验 squad 页面读取当前球员池，写入 `squadReference`。它不调用 API-Football，不消耗 API-Football quota，也不会触发 API-Football 风控。

当前用途：

- 补齐没有 `squadReference` 的队伍。
- 给 AI 比分预测提供赛前阵容参考。
- 在确认首发出来前，作为比“完全没有阵容信息”更稳定的参考层。

缓存策略：

| 数据 | TTL |
|------|-----|
| `squadReference` | 2 个月 |
| 确认首发/战术 | 短缓存，按同步源实际状态刷新 |
| legacy 球员统计 | 24 小时 |

本地运行仍必须使用真实来源数据。不要为了 UI 或预测补 demo/sample/fixture 数据。

---

## 三、Legacy API-Football 球员统计

这个端点仍存在，但它正在逐步降级为 legacy。新功能不要依赖它做赛前预测；前端也必须把它当作可用性不稳定的增强数据。

### 端点

```http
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
          "shots": { "total": 4, "on": 3 },
          "goals": { "total": 2, "conceded": 0, "assists": 1 },
          "passes": { "total": 16, "accuracy": "10", "key": 2 },
          "tackles": { "total": 1, "blocks": 0, "interceptions": 1 },
          "duels": { "total": 10, "won": 5 },
          "dribbles": { "attempts": 3, "success": 1, "past": 1 },
          "fouls": { "drawn": 4, "committed": 1 },
          "cards": { "yellow": 0, "red": 0 },
          "penalty": { "scored": 0, "missed": 0, "won": 0, "saved": 0 }
        }
      }
    ]
  }
}
```

### `status` 可能的值

| 值 | 含义 |
|----|------|
| `"available"` | 有球员统计数据 |
| `"empty"` | 比赛尚未进行，无数据 |
| `"not_available"` | 找不到对应的 legacy provider 比赛 |

### 使用建议

```javascript
async function loadLegacyPlayerStats(matchId) {
  const res = await fetch(`/api/world-cup/matches/${matchId}/apifootball`);
  const json = await res.json();
  const data = json.data;

  if (data.status !== 'available') {
    return null;
  }

  const byTeam = {};
  for (const player of data.playerStats) {
    (byTeam[player.teamName] ||= []).push(player);
  }

  return byTeam;
}
```

UI 上不要把该端点失败视为详情页失败。它只是增强层。

---

## 四、数据可用性时间线

以一场世界杯比赛为例：

| 时间 | squadReference | 伤停 | 确认首发 | 战术 | legacy 球员统计 |
|------|:--------------:|:----:|:--------:|:----:|:----------------:|
| 赛前 24h+ | fresh/stale | 未知 | 暂无 | 未知 | empty |
| 赛前 1h | fresh/stale | 未知 | 已确认 | 完整/部分 | empty |
| 比赛中 | fresh/stale | 未知 | 已确认 | 完整/部分 | available/empty |
| 赛后 | fresh/stale | 未知 | 已确认 | 完整/部分 | available/empty |

伤停列通常仍为未知，因为目前没有稳定、低风险、可持续的免费伤停数据源。

---

## 五、迁移方向

API-Football 后续按 legacy 处理：

- 不再为了赛前 AI 预测新增 API-Football 依赖。
- 不再用 API-Football 补全全队球员池；使用 `public_squads`。
- 保留已入库的 API-Football squad snapshot，可继续作为历史真实来源读取。
- `/api/world-cup/matches/<match_id>/apifootball` 暂时保留给已赛球员技术统计，但前端必须容错。
- 如果 legacy provider quota、限速或账号状态异常，页面应展示缺失/不可用状态，而不是使用假数据。
