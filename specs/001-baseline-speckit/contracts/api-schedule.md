# Contract: SportsBoard HTTP Interface

## GET /

Returns the dashboard HTML. When `dist/index.html` exists, the built Vite app is served. Otherwise, the static fallback in `public/index.html` is served.

## GET /sports-kanban/

Redirects to `/` with HTTP 302.

## GET /health

Returns service health.

```json
{
  "status": "ok"
}
```

## GET /api/schedule

Returns normalized sports schedule data.

### Query Parameters

| Parameter | Required | Default | Rules |
|-----------|----------|---------|-------|
| `start` | No | Effective sports slate date | Must be `YYYY-MM-DD` when provided |
| `days` | No | `3` | Integer from `1` to `7` |
| `tz` | No | `Asia/Shanghai` | Valid IANA timezone |
| `sports` | No | `nba,mlb,wc,tennis,f1` | Comma-separated non-empty sport keys |

### Success Response

HTTP 200.

Required top-level fields:

- `generatedAt`
- `timezone`
- `dayCount`
- `days`
- `sources`
- `warnings`
- `hasLive`
- `events`
- `eventsByDay`
- `cacheStatus`
- `cacheAge`
- `refreshedAt`
- `refreshing`
- `cache`

Example shape:

```json
{
  "generatedAt": "2026-06-08T20:00:00+08:00",
  "timezone": "Asia/Shanghai",
  "dayCount": 3,
  "days": [],
  "sources": {
    "nba": {
      "source": "espn-api",
      "status": "ok",
      "fetchedAt": "2026-06-08T12:00:00+00:00"
    }
  },
  "warnings": [],
  "hasLive": false,
  "events": [],
  "eventsByDay": {},
  "cacheStatus": "fresh",
  "cacheAge": 12.345,
  "refreshedAt": "2026-06-08T12:00:00+00:00",
  "refreshing": false,
  "cache": {
    "key": "abcdef1234567890",
    "status": "fresh",
    "age": 12.345,
    "refreshedAt": "2026-06-08T12:00:00+00:00",
    "refreshing": false
  }
}
```

### Client Error Responses

HTTP 400 is returned for invalid parameters.

```json
{
  "error": true,
  "message": "days must be between 1 and 7",
  "httpStatus": 400,
  "retryAfterMs": 30000
}
```

### Upstream Failure Response

HTTP 502 is returned when all requested sports sources fail and no usable data remains.

```json
{
  "error": true,
  "message": "all requested sports data sources failed",
  "httpStatus": 502,
  "details": {
    "nba": "source failed"
  },
  "retryAfterMs": 30000,
  "sources": {},
  "warnings": []
}
```
