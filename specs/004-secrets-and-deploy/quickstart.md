# Quickstart: Manage Sports-Board API Keys and Deploy to Production

This is the operator's cookbook for the four day-to-day flows: add a new key, rotate an existing key, deploy on demand, and recover from a fresh server. All commands below are runnable verbatim on the operator's macOS laptop.

> **Superseded:** The API-Football example (line ~35, 39) and the APIFOOTBALL_KEY sanity-gate triage (line ~177) are historical. API-Football was retired in commit `d7629ef` — the `/apifootball` endpoint is gone, the key is no longer rendered to production `.env`, and the corresponding entry in `ops-hub/secrets.age` is dormant. The same cookbook steps still apply for rotating `SPORTS_BOARD_DEEPSEEK_API_KEY`, `SPORTS_BOARD_ODDS_API_KEYS`, and any new `SPORTS_BOARD_*` keys.

## Prerequisites

- `age` installed (`brew install age`).
- Age private key present at `~/.config/age/key.txt` (mode `0600`).
- `ops-hub` cloned at `~/ops-hub` with `bin/ops` on `$PATH`, or invoked by absolute path.
- SSH access to `ubuntu@43.131.233.151` (key-based or password from the `TENCENT_SSH_PASSWORD` ops secret).
- This repo cloned at `~/workspace/sports-board`.

Verify with one command:

```bash
test -f ~/.config/age/key.txt \
  && ops secrets get TENCENT_SSH_PASSWORD >/dev/null \
  && ssh -o ConnectTimeout=5 ubuntu@43.131.233.151 'echo ok' \
  && echo "✓ ready"
```

If any line fails, fix it before continuing.

---

## Flow 1: Rotate An Existing Key (Most Common)

**Use case**: API-Football emailed you a quota warning, or DeepSeek expired your key. Replace the value, redeploy, done.

```bash
# 1. Open the encrypted vault in your $EDITOR (decrypted to a tmpfs-backed mktemp).
ops secrets edit

# 2. In the editor: find the line, change the value, save, close.
#    Example: change SPORTS_BOARD_APIFOOTBALL_KEY=<old> to SPORTS_BOARD_APIFOOTBALL_KEY=<new>.
#    Result: secrets.age is re-encrypted with both recipients (Mac + Tencent root).

# 3. Confirm the new value is in the vault.
ops secrets get SPORTS_BOARD_APIFOOTBALL_KEY | head -c 10 ; echo "…"

# 4. Deploy. This regenerates /opt/sports-board/.env on production and restarts gunicorn.
bash ~/ops-hub/deploy/sports-board/deploy.sh

# 5. Verify the new key is live.
curl -sS https://sport.lemonation.cloud/api/world-cup/matches/wc-760417/apifootball \
  | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['data']['status'])"
# Expected: "available"  (was "not_available" or error before)
```

**Cost**: ~30s for the deploy + ~2s for the verify. **Files touched**: one (`secrets.age`).

---

## Flow 2: Add A Brand-New API Key

**Use case**: You wire up a new vendor — for example, `MY_NEW_VENDOR_API_KEY` for a new feature.

```bash
# 1. Add the value to the encrypted vault. Use the SPORTS_BOARD_ prefix.
ops secrets edit
# In the editor: add the line
#   SPORTS_BOARD_MY_NEW_VENDOR_API_KEY=<value>

# 2. Map the secret to the runtime env var in deploy.sh.
$EDITOR ~/ops-hub/deploy/sports-board/deploy.sh
# Inside the ENV_MAP=( ... ) block, add:
#   "MY_NEW_VENDOR_API_KEY:SPORTS_BOARD_MY_NEW_VENDOR_API_KEY"

# 3. Commit and push ops-hub so the change is durable.
cd ~/ops-hub
git add secrets/secrets.age deploy/sports-board/deploy.sh
git commit -m "secrets(sports-board): add MY_NEW_VENDOR_API_KEY"
git push

# 4. In the sports-board app code, read it the same way you'd read any other env var.
#    e.g. os.environ.get("MY_NEW_VENDOR_API_KEY")
#    Commit that on the sports-board side as usual.

# 5. Deploy.
bash ~/ops-hub/deploy/sports-board/deploy.sh

# 6. Sanity-check the env file landed correctly.
ssh ubuntu@43.131.233.151 'sudo cat /opt/sports-board/.env | grep MY_NEW_VENDOR'
# Expected: MY_NEW_VENDOR_API_KEY=<value>

# 7. Sanity-check systemd actually loaded it.
ssh ubuntu@43.131.233.151 'sudo systemctl show sports-board.service -p Environment' | tr ' ' '\n' | grep MY_NEW_VENDOR
```

**Cost**: ~5 minutes total including code change. **Files touched**: three (`secrets.age`, `deploy.sh`, application code).

See [contracts/secrets-pipeline.md](./contracts/secrets-pipeline.md) for the full add-checklist.

---

## Flow 3: Deploy On Demand (No Secret Change)

**Use case**: You changed application code in `sports-board` and want it on production.

```bash
# From any directory.
bash ~/ops-hub/deploy/sports-board/deploy.sh
```

Watch the seven-step progress trail. The script aborts on the first error.

```text
==> [1/7] sync app source -> ubuntu@43.131.233.151:/opt/sports-board
==> [2/7] sync ops deploy assets
==> [3/7] render .env from ops secrets
==> [4/7] build frontend and Python venv on remote
==> [5/7] install/restart systemd
==> [6/7] ensure Caddy import + reload
==> [7/7] health checks
{"status":"ok"}
● sports-board.service - SportsBoard Flask/Gunicorn service
     Active: active (running) since …
✓ sports-board deployed to https://sport.lemonation.cloud/
```

If step 7 prints anything other than `{"status":"ok"}` and `Active: active (running)`, see [Flow 6: Triage](#flow-6-triage-a-broken-deploy).

---

## Flow 4: Recover From A Cold Server

**Use case**: The VM was rebuilt, or you migrated to a different host, or `/opt/sports-board/` was lost.

```bash
# 1. Make sure systemd, caddy, python3, npm, and rsync are installed on the new host.
ssh ubuntu@<new-host> 'systemctl --version && caddy version && python3 --version && npm --version && rsync --version' | head -8

# 2. If the host IP changed, edit ops-hub/portfolio.yaml and deploy.sh to point at it,
#    OR override at runtime:
SPORTS_BOARD_REMOTE_HOST=<new-host> bash ~/ops-hub/deploy/sports-board/deploy.sh

# 3. Wait for step 7 health check. The first deploy will be slow because:
#    - npm ci builds dist/ from scratch
#    - python venv installs requirements.txt
#    - Caddy must obtain TLS certs for sport.lemonation.cloud
#    Expect ~3-5 minutes wall-clock end-to-end.

# 4. Verify the new VM is serving real data.
curl -sS https://sport.lemonation.cloud/health
# Expected: {"status":"ok"}
```

---

## Flow 5: Inspect Production State

```bash
# What env vars does systemd think the service has? (values are visible to root only)
ssh ubuntu@43.131.233.151 'sudo systemctl show sports-board.service -p Environment'

# What's actually on disk?
ssh ubuntu@43.131.233.151 'sudo ls -la /opt/sports-board/.env && sudo cat /opt/sports-board/.env | sed "s/=.*/=***/"'

# Service status + last 50 log lines.
ssh ubuntu@43.131.233.151 'sudo systemctl status sports-board.service && sudo journalctl -u sports-board.service -n 50 --no-pager'

# Or via ops-hub shortcut:
ops logs sports-board

# Probe the API-Football endpoint live:
curl -sS https://sport.lemonation.cloud/api/world-cup/matches/wc-760417/apifootball \
  | python3 -m json.tool | head -25
```

---

## Flow 6: Triage A Broken Deploy

| Symptom | Likely cause | Fix |
|---|---|---|
| Step 3 logs `! missing secret: SPORTS_BOARD_X (skipped)` | The `ENV_MAP` row references a secret name that doesn't exist in `secrets.age`. | `ops secrets edit` to add it, OR fix the typo in `deploy.sh`. |
| Step 3 errors with `✗ APIFOOTBALL_KEY missing from rendered .env` | The age key on your laptop can't decrypt, or `SPORTS_BOARD_APIFOOTBALL_KEY` isn't in the vault. | Verify with `ops secrets cat \| grep SPORTS_BOARD_APIFOOTBALL_KEY`. If empty, add it. If present but `ops secrets cat` outputs nothing, fix `~/.config/age/key.txt`. |
| Step 7 health check times out | gunicorn failed to start. | `ops logs sports-board` and grep for `ImportError`, `OperationalError`, or `KeyError`. |
| `/api/world-cup/matches/.../apifootball` returns 500 with `database is locked` | A concurrent sync is holding the SQLite write lock for too long. | Already fixed in commit `0c8dda8` — confirm prod is past that commit with `ssh ubuntu@… 'cd /opt/sports-board && git log --oneline -1 2>/dev/null \|\| stat -c %y server.py'`. Redeploy if stale. |
| Endpoint returns `status: not_available` | API-Football has no fixture matching this match (e.g. match outside the today±1 day window) — see [wc_sync._find_apifootball_fixture_id](../../wc_sync.py) which uses a 3-day window. | Not a secrets problem. The key is working; the lookup just missed. Confirm via `curl -sS https://sport.lemonation.cloud/api/world-cup/matches/<DIFFERENT_MATCH_ID>/apifootball`. |
| Endpoint returns `status: error` from `RuntimeError: No API-Football key configured` | `APIFOOTBALL_KEY` is genuinely absent on the production process. | Re-run the deploy. If still broken, ssh in and run `sudo systemctl show sports-board.service -p Environment` — if the env line is empty, the `EnvironmentFile=-/opt/sports-board/.env` is not seeing the file. Verify the file exists with `sudo ls -la /opt/sports-board/.env`. |

---

## Flow 7: Validate The Pipeline Without Touching Production

```bash
# 1. Decrypt locally and grep without ever touching the file.
ops secrets cat | grep ^SPORTS_BOARD_ | sed 's/=.*/=***/' | sort
# Should list 12 entries (APIFOOTBALL_KEY + 5 DEEPSEEK_* + 6 ODDS_API_*).

# 2. Render the env file the deploy script would produce, locally, without scp'ing it.
bash -c '
OPS_ROOT=~/ops-hub
ENV_MAP=(
    "APIFOOTBALL_KEY:SPORTS_BOARD_APIFOOTBALL_KEY"
    "DEEPSEEK_API_KEY:SPORTS_BOARD_DEEPSEEK_API_KEY"
    "DEEPSEEK_MODEL:SPORTS_BOARD_DEEPSEEK_MODEL"
    "ODDS_API_KEYS:SPORTS_BOARD_ODDS_API_KEYS"
    "ODDS_API_SPORT_KEY:SPORTS_BOARD_ODDS_API_SPORT_KEY"
)
for entry in "${ENV_MAP[@]}"; do
    dest="${entry%%:*}"
    src="${entry#*:}"
    value=$("$OPS_ROOT/bin/ops" secrets get "$src" 2>/dev/null)
    [[ -n "$value" ]] && echo "$dest=***"
done
'
# Should print 5 lines, all ending with =***.
```

If both checks pass, the pipeline is healthy and the next `deploy.sh` will succeed.
