# Quickstart: SportsBoard Baseline Migration

## Prerequisites

- Python 3.11 or newer
- Node.js and npm
- Network access for external sports source checks

## Install and Build

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
npm install
npm run build
```

## Run the Local Service

```bash
python3 server.py
```

The default service URL is `http://127.0.0.1:4311/`.

If port 4311 is unavailable:

```bash
PORT=4312 python3 server.py
```

## Frontend-Only Development

Start Flask on the proxy target:

```bash
PORT=4312 python3 server.py
```

Start Vite:

```bash
npm run dev
```

Open the Vite URL printed by the dev server. Vite proxies `/api` and `/health` to `http://127.0.0.1:4312`.

## Baseline Validation

```bash
python3 -m py_compile server.py sports_sources.py schedule_response_cache.py cache_maintenance.py
python3 -c "import flask, httpx, bs4, lxml; print('deps ok')"
npm run build
curl http://127.0.0.1:4311/health
curl "http://127.0.0.1:4311/api/schedule?days=1&sports=mlb,f1"
curl -s http://127.0.0.1:4311/ | grep -E "assets/.+\\.js"
curl -I http://127.0.0.1:4311/sports-kanban/
```

Expected outcomes:

- Python files compile without syntax errors.
- Python dependencies import successfully.
- Frontend build completes and writes `dist/`.
- `/health` returns `{"status":"ok"}`.
- `/api/schedule` returns normalized schedule data or a structured upstream failure if every requested source is unavailable.
- `/` serves HTML that references built frontend assets after `npm run build`.
- `/sports-kanban/` redirects to `/`.
