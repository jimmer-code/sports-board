# Implementation Plan: Secrets Pipeline and Production Deploy

**Branch**: `004-secrets-and-deploy` | **Date**: 2026-06-13 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/004-secrets-and-deploy/spec.md`

**Note**: This plan documents an already-shipped pipeline. There is no implementation work item — see [tasks.md](./tasks.md) for the verification checklist.

**Superseded note**: API-Football was retired in commit `d7629ef`. The `wc_apifootball.py` row in the file layout (line ~81) and the `APIFOOTBALL_KEY` rows in `ENV_MAP` / the sanity gate (line ~133, 147) are historical — the deploy script no longer renders that env var. The rest of the pipeline still applies.

## Summary

The secrets pipeline lives in two repositories. `ops-hub` (private, [github.com/jimmer-code/ops-hub](https://github.com/jimmer-code/ops-hub)) holds the encrypted credential vault, the systemd unit, the Caddy site block, and the rsync-based deploy script. `sports-board` (this repository) holds the application code, which reads credentials exclusively via `os.environ.get(...)` after `_load_local_env()` has populated the process environment from a sibling `.env` file. The deploy script renders that `.env` file fresh from `ops secrets` on each invocation, scps it to `/opt/sports-board/.env` with `chmod 0600`, then restarts the systemd-managed gunicorn process.

The decision to split the pipeline across two repos is intentional: `sports-board` stays focused on the application and ships nothing operationally sensitive; `ops-hub` owns deployment and credential lifecycle uniformly across all of the operator's projects (`bank-weekly-task`, `jukuan-stock`, `xiangqin`, `ai-goofish-monitor`, `law-skill-mcp`, `sports-board`, `trend-trader`). Patterns are uniform across those projects — the `SPORTS_BOARD_` prefix in the vault and the ENV_MAP indirection in deploy.sh both follow the existing `GOOFISH_*` / `JUKUAN_*` conventions.

## Technical Context

**Language/Version**: Bash 3.2-compatible (so the deploy script runs on a stock macOS without Homebrew bash). Python 3.11+ for the application that consumes the rendered env.

**Primary Dependencies**: `age` (encryption), `rsync` over `ssh` (transport), `systemd` with `EnvironmentFile=` directive (process env injection), gunicorn (application process supervisor). No new runtime dependencies are introduced — every tool was already in use by sibling projects.

**Storage**: Encrypted secrets at `ops-hub/secrets/secrets.age`. The rendered runtime file at `/opt/sports-board/.env` on the production VM (mode `0600`, owner `ubuntu:ubuntu`). The systemd unit at `/etc/systemd/system/sports-board.service`, sourced from `ops-hub/deploy/sports-board/sports-board.service`.

**Testing**: Smoke-tested by `bash -n deploy.sh` (syntax) plus a guarded `grep -q '^APIFOOTBALL_KEY=' "$ENV_TMP"` sanity check inside step 3 of the script. End-to-end validation is the `/health` and `/api/world-cup/matches/<id>/apifootball` curl checks in step 7.

**Target Platform**: Production runs on Tencent Cloud VM `43.131.233.151` (Ubuntu, `ubuntu` user). Deploy script runs on the operator's macOS laptop. Same secrets file decryptable on Tencent (root) so a future webhook-driven deploy can render envs server-side without involving the laptop.

**Project Type**: Operations / deployment pipeline. No new application module is added by this feature.

**Performance Goals**: Cold deploy completes in under 90s on home broadband (rsync delta + Python venv pip install + npm ci dominate). Warm redeploy (no dependency change) completes in under 30s. Render step 3 alone is under 2s — twelve `ops secrets get` calls, each ~150ms (age decrypt).

**Constraints**:

- No plaintext credential value may exist anywhere in the sports-board repo, including comments, fixtures, or build output.
- The deploy script must work from a fresh `git clone` of `ops-hub` with no setup beyond having age keys at `~/.config/age/key.txt`.
- macOS bash 3.2 — no `declare -A`, no `mapfile`, no `readarray`.
- `rsync --delete` against `/opt/sports-board/` means the env file must be either inside the rsync source (and excluded from the rsync) or rendered after the rsync. We chose render-after to keep the developer's local `.env` strictly local.

**Scale/Scope**: Single operator, single production host, eight tracked SportsBoard env vars at time of writing. Designed so adding the ninth, tenth, twentieth costs one `ENV_MAP` line each.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The current `.specify/memory/constitution.md` remains the default placeholder template and contains no enforceable project-specific MUST or SHOULD statements. The `AGENTS.md` Local Data Policy is honored: this feature does not introduce demo or fixture data, does not store provider keys outside the encrypted vault, and does not bypass any provider's terms.

## Project Structure

### Documentation (this feature)

```text
specs/004-secrets-and-deploy/
├── spec.md                                  # Feature spec (operator scenarios)
├── plan.md                                  # This file
├── quickstart.md                            # Operator cookbook
└── contracts/
    └── secrets-pipeline.md                  # Naming + lifecycle contract
```

No `data-model.md` (no application schema), no `tasks.md` (no net new implementation work — the pipeline is shipped).

### Source Code (ops-hub repository — github.com/jimmer-code/ops-hub)

```text
ops-hub/
├── secrets/
│   ├── secrets.age                          # age-encrypted KV vault (committed)
│   └── recipients.txt                       # age public keys (Mac + Tencent)
├── bin/ops                                  # CLI: ops secrets edit|cat|get
├── deploy/sports-board/
│   ├── sports-board.service                 # systemd unit with EnvironmentFile=-/opt/sports-board/.env
│   ├── deploy.sh                            # 7-step pipeline (rsync + render + restart)
│   └── Caddyfile                            # reverse proxy site block
└── portfolio.yaml                           # registered project entry
```

### Source Code (sports-board repository — this repo)

```text
sports-board/
├── server.py                                # _load_local_env() reads ./.env into os.environ
├── wc_apifootball.py                        # consumes APIFOOTBALL_KEY / APIFOOTBALL_KEYS
├── wc_predictions.py wc_ai_analysis.py      # consume DEEPSEEK_* vars
├── sports_sources.py                        # consumes ODDS_API_*
└── .env                                     # local dev file, gitignored, never copied to prod
```

## Change Inventory

The pipeline was assembled across these commits:

| Repository | Commit | Purpose |
|---|---|---|
| `sports-board` | `692ce1e` | Widened API-Football fixture lookup window (unrelated to secrets but discovered while debugging the prod missing-data symptom). |
| `sports-board` | `0c8dda8` | `wc_database.get_connection` adds `timeout=10` + `PRAGMA busy_timeout=10000`; `wc_player_i18n.batch_resolve_zh` commits per player. Required because the multi-worker gunicorn deploy surfaced an SQLite write-contention bug that masked the secrets issue at first triage. |
| `ops-hub` | `1f7f494` | Registered sports-board in `portfolio.yaml`; added `deploy/sports-board/{sports-board.service,deploy.sh,Caddyfile}`; added 12 `SPORTS_BOARD_*` entries to `secrets.age`. |

## Phase 0: Research — Why This Shape

### Why not store secrets in `sports-board/.env` and commit-with-encryption?

Considered. Rejected because:

1. Operationally, the operator already has `ops-hub` as the single source of truth for credentials across seven projects. A separate vault per project means seven places to rotate a shared key (e.g. if the operator stops using DeepSeek and migrates to OpenAI for both `sports-board` and another project, one vault is one diff).
2. The `age` decryption key lives at one canonical path per machine (`~/.config/age/key.txt`). Per-project vaults would multiply the recipient management.
3. `ops-hub` already implements the rotation, deployment, and recipient-management workflows. Reusing them is cheaper than reimplementing them.

### Why render `.env` at deploy time instead of using `Environment=KEY=VAL` directly in the systemd unit?

Considered. Rejected because:

1. Embedding secrets in the unit file means committing the rendered unit (with secrets) somewhere, or rendering and scp'ing the unit each deploy. The first is unacceptable; the second is no simpler than rendering `.env`.
2. `EnvironmentFile=` is the standard pattern, well-understood by systemd, and trivial for `systemctl show <unit>` to inspect when debugging.
3. The application already had `_load_local_env()` for local development. Reusing the same file format on production means local and prod read credentials the same way — closing a class of "works on my machine" issues.

### Why bash 3.2 compatibility instead of requiring Homebrew bash 5?

Considered. Rejected because:

1. The deploy script is the disaster-recovery tool. It must run on a vanilla Mac, possibly even on someone else's machine if the operator is incapacitated and grants access. Requiring `brew install bash` is a footgun.
2. The cost of compatibility is one pattern (`"dest:src"` list with parameter expansion `${entry%%:*}` / `${entry#*:}`) versus `declare -A`. Negligible.
3. Drop-in checked via `bash -n deploy.sh` and a controlled smoke test with `bash -c '...'` using only 3.2 features.

### Why two-recipient encryption (Mac + Tencent root)?

The future state allows a webhook-driven deploy where Tencent itself decrypts secrets and renders the env file — no laptop needed. Today's deploy uses the Mac recipient; the Tencent recipient is provisioned for when push-to-deploy lands for sports-board. Adding a recipient later requires a re-encrypt with both keys present, which we want to avoid postponing.

## Phase 1: Design Highlights

### Rendering algorithm (deploy.sh step 3)

```text
ENV_MAP = [
    "APIFOOTBALL_KEY:SPORTS_BOARD_APIFOOTBALL_KEY",
    "DEEPSEEK_API_KEY:SPORTS_BOARD_DEEPSEEK_API_KEY",
    ...
]

for entry in ENV_MAP:
    dest = entry.split(":")[0]
    src  = entry.split(":")[1]
    value = ops secrets get src
    if value:
        emit "{dest}={value}" to ENV_TMP
    else:
        warn "missing secret: {src}" and continue

if "APIFOOTBALL_KEY=" not in ENV_TMP:
    abort  # hard gate on the one credential the new feature requires

rsync ENV_TMP -> remote:/opt/sports-board/.env
ssh remote: chown ubuntu:ubuntu /opt/sports-board/.env && chmod 0600
```

### Systemd unit shape

```ini
[Service]
EnvironmentFile=-/opt/sports-board/.env       # leading "-" → tolerate missing file on cold deploy
Environment=PORT=4311                         # non-secret defaults stay declarative in the unit
Environment=PYTHONUNBUFFERED=1
ExecStart=/opt/sports-board/.venv/bin/gunicorn -w 2 --timeout 120 -b 127.0.0.1:4311 server:app
```

### Application-side consumer pattern

```python
# server.py — runs at import time, before Flask wires routes
def _load_local_env() -> None:
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and key not in os.environ:
            os.environ[key] = value

_load_local_env()
```

The deliberate `if key not in os.environ` clause means systemd's `EnvironmentFile=` takes precedence — when both inject the same key, systemd wins. That keeps the production process strictly under systemd's control even if a stray `.env` file is left lying around.

## Complexity Tracking

| Component | Why it exists | Could it be simpler? |
|---|---|---|
| `ENV_MAP` indirection (SPORTS_BOARD_X → X) | Project namespacing in the shared vault. | Only if sports-board owned its own vault — see Phase 0 research, rejected. |
| `bash 3.2`-style array iteration | Disaster-recovery on vanilla Mac. | Only if we required Homebrew bash 5 — see Phase 0 research, rejected. |
| Both `EnvironmentFile=` AND `_load_local_env()` | Local dev parity. | Could drop `_load_local_env()` if we required all developers to use systemd or `direnv` locally — not a trade we want. |
| `--exclude '.env'` in rsync | Local dev `.env` must not pollute production. | Only if developers never had local `.env` — but they always will, and we want it that way. |
