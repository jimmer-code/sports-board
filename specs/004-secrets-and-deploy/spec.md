# Feature Specification: Secrets Pipeline and Production Deploy

**Feature Branch**: `004-secrets-and-deploy`

**Created**: 2026-06-13

**Status**: Shipped (documents existing behavior) — **partially superseded**: API-Football was retired in commit `d7629ef`. The `APIFOOTBALL_KEY` rows, the `apifootball`/`apifootball_squads` sync scopes, and `wc_apifootball.py` are gone. Treat those parts of this spec as historical; the secrets-pipeline contract for `DEEPSEEK_*` and `ODDS_API_*` keys remains valid. See `AGENTS.md` "Retired Dependencies" and `docs/score-prediction-archive.md` for the current picture.

**Input**: User description: "为本项目的 API key 配置和线上同步、轮换机制写一份 Spec Kit 风格的文档。"

## Summary

SportsBoard is a single-operator (Jimmy) dashboard whose backend depends on several third-party API credentials — API-Football, DeepSeek (AI judgement), and The Odds API (bookmaker odds). This feature documents how those credentials flow from a developer machine, through the `ops-hub` central secrets store, onto the production Tencent VM where the gunicorn-backed Flask service reads them at runtime, and how they are rotated when a key is changed or compromised.

This is operations documentation for behavior that has already shipped — the relevant code lives in the [`ops-hub`](https://github.com/jimmer-code/ops-hub) repository (deploy script, systemd unit, encrypted secrets) and in this repository (`server.py:_load_local_env()`, the API client modules that read `os.environ`). No application code change is required to follow this spec.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Add A New API Key Without Restarting Everything (Priority: P1)

As the operator, I want to add a new backend API key (for example a third or fourth API-Football key for higher quota), provide a single value, and have it land on production after one deploy command — without manually editing systemd units, ssh'ing to the server to drop files, or restarting unrelated services.

**Why this priority**: This is the everyday flow. If adding a key is painful, the operator hand-edits the production server, which silently drifts from the ops-hub source of truth and the next deploy wipes the change.

**Independent Test**: Can be tested by picking any net-new env var the application reads, running `ops secrets edit` to add `SPORTS_BOARD_<NEW_KEY>=<value>`, mapping it inside `deploy.sh`'s `ENV_MAP`, running `bash ~/ops-hub/deploy/sports-board/deploy.sh`, and confirming with `ssh ubuntu@43.131.233.151 'sudo cat /opt/sports-board/.env'` that the new line is present and `sudo systemctl show sports-board.service -p Environment` reflects it after the service restart.

**Acceptance Scenarios**:

1. **Given** the operator adds `SPORTS_BOARD_NEW_KEY=...` to `secrets.age` via `ops secrets edit`, **When** they run `deploy.sh` with the matching `ENV_MAP` entry, **Then** `/opt/sports-board/.env` contains `NEW_KEY=...` with mode `0600` and gunicorn picks it up on restart.
2. **Given** an `ENV_MAP` row references a secret name that does not exist in `secrets.age`, **When** deploy.sh's step 3 runs, **Then** it prints `! missing secret: SPORTS_BOARD_X (skipped)` to stderr and continues — only `APIFOOTBALL_KEY` is treated as fatal and aborts the deploy.
3. **Given** the deploy renders successfully, **When** the operator queries the service, **Then** the credential is reachable as `os.environ["NEW_KEY"]` inside any handler.

---

### User Story 2 - Rotate A Compromised Or Expired Key (Priority: P1)

As the operator, I want to replace a leaked or expired API key on production within minutes, without losing other secrets, without changing application code, and with a single auditable diff in the ops-hub repository.

**Why this priority**: Keys do leak — a stray screenshot, an accidental commit, a vendor reset. The rotation path must be obvious and fast or the operator skips the rotation, which is worse than not having a process at all.

**Independent Test**: Can be tested by picking any existing `SPORTS_BOARD_*` key, running `ops secrets edit`, changing its value, running `deploy.sh`, and confirming the new value reaches the gunicorn process (e.g. via `sudo grep <new-suffix> /opt/sports-board/.env`).

**Acceptance Scenarios**:

1. **Given** an API key has been compromised, **When** the operator updates `secrets.age` with a new value via `ops secrets edit` and runs `deploy.sh`, **Then** `/opt/sports-board/.env` is rewritten with the new value, the systemd service restarts, and the next request through the affected API client uses the new key.
2. **Given** the value changes, **When** the deploy completes, **Then** the previous value exists nowhere on the production filesystem except in process memory of any worker that has not yet recycled — a `gunicorn --reload` happens automatically as part of systemd restart.
3. **Given** the new value is wrong (e.g. typo, vendor rejected), **When** the next API call fires, **Then** the application returns the real provider error (HTTP 401 / 429) rather than silently substituting cached or fixture data — per the [Local Data Policy](../../AGENTS.md).

---

### User Story 3 - Recover From A Cold Production Box (Priority: P2)

As the operator, after a server reinstall, restore-from-snapshot, or a fresh Tencent VM, I want to bring sports-board back online with one deploy command and zero manual file copying of secrets.

**Why this priority**: This is a disaster-recovery scenario, low frequency but high stakes. The pipeline must be self-contained enough that the operator does not have to remember which files used to live where.

**Independent Test**: Can be tested by deleting `/opt/sports-board/.env` on the server, running `deploy.sh` from the developer machine, and confirming the file is regenerated and the service is healthy.

**Acceptance Scenarios**:

1. **Given** `/opt/sports-board/.env` does not exist (cold box, fresh VM), **When** the operator runs `deploy.sh`, **Then** the file is rendered, scp'd up, chmod'd to `0600`, and systemd starts cleanly because the unit declares `EnvironmentFile=-/opt/sports-board/.env` with a leading `-` for tolerance.
2. **Given** the operator's Mac is the source of truth for the age private key, **When** they ssh in fresh and the path is consistent (`~/.config/age/key.txt`), **Then** `ops secrets get SPORTS_BOARD_APIFOOTBALL_KEY` resolves and deploy.sh succeeds without prompting.

---

### User Story 4 - Local Development Should Mirror Production (Priority: P2)

As a developer iterating locally, I want my application to read API keys the same way the production process does, so that an integration that works locally also works on production with no environment-specific glue.

**Why this priority**: Drift between local and production env-loading is a classic source of "works on my machine" outages. The contract here is "always read from `os.environ`, populated by `_load_local_env()` from a sibling `.env`".

**Independent Test**: Can be tested by curl'ing the same `/api/world-cup/matches/<id>/apifootball` endpoint locally and on production and confirming both return real provider data (or both return the same provider-error state).

**Acceptance Scenarios**:

1. **Given** local `.env` and production `/opt/sports-board/.env` contain the same `APIFOOTBALL_KEY` value, **When** the same fixture id is requested, **Then** both environments return identical `playerStats` length.
2. **Given** the operator wants to test a candidate key locally first, **When** they put it in `.env` and reload the service, **Then** they can validate the key without involving the production pipeline.

### Edge Cases

- **What happens when the operator forgets to map a new secret in `deploy.sh`'s `ENV_MAP`?** The value sits encrypted in `secrets.age` but never reaches `/opt/sports-board/.env`. The application reads `os.environ.get(...)` and sees `None`. The relevant API client raises a `RuntimeError` (see `wc_apifootball._api_get`) and the endpoint returns `status: error` to the frontend.
- **What happens if `ops secrets get` returns empty for a non-fatal key?** Step 3 logs `! missing secret: SPORTS_BOARD_X (skipped)` and continues. The corresponding env var is simply not written to `/opt/sports-board/.env`, so the application falls back to whatever default the code provides (e.g. `DEEPSEEK_MODEL` defaults to `deepseek-chat`).
- **What happens if two operators deploy concurrently?** The rsync `--delete` step would race for `/opt/sports-board/`, then both would try `systemctl restart`. Outcome: undefined ordering; one of the two `.env` versions wins. Mitigation: this is a single-operator project; if it ever isn't, an advisory lock under `/var/lock/sports-board-deploy` is the right next step.
- **What happens when the age key on the Mac is missing or corrupted?** `ops secrets get` returns empty for every key, deploy.sh aborts at the sanity gate (`grep APIFOOTBALL_KEY` returns 0). No partial deploy is committed because step 3 runs before `systemctl restart`.
- **What happens when the production `.env` is hand-edited?** The next deploy overwrites it. This is intentional — `ops-hub/secrets/secrets.age` is the single source of truth. Operators must never hand-edit production `.env`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST source production API credentials from `ops-hub/secrets/secrets.age` (age-encrypted, two-recipient: Mac + Tencent root). No credential value MUST be checked into git in plaintext.
- **FR-002**: Every operator-facing operation (add / change / rotate / inspect) MUST be reachable through the `ops` CLI: `ops secrets edit`, `ops secrets cat`, `ops secrets get KEY`.
- **FR-003**: The deploy pipeline MUST render `/opt/sports-board/.env` from `ops secrets`, NOT from the developer's local `.env`. Local `.env` and `.env.local` MUST be excluded from the rsync to prevent dev-only values leaking to production.
- **FR-004**: The rendered `/opt/sports-board/.env` MUST be writable only by `ubuntu` (`chmod 0600`, owned by `ubuntu:ubuntu`).
- **FR-005**: The systemd unit MUST load `/opt/sports-board/.env` via `EnvironmentFile=-/opt/sports-board/.env` with the leading dash so a missing file does not block service start on a cold deploy.
- **FR-006**: Application code MUST read credentials via `os.environ.get(KEY)` only. No code path is allowed to read directly from `.env`, `secrets.age`, or any vendor-specific keyring.
- **FR-007**: The deploy script MUST abort if `APIFOOTBALL_KEY` cannot be rendered, because that key is the one the new World Cup feature depends on. Other keys (DEEPSEEK_*, ODDS_API_*) MAY be missing without aborting — the app degrades to provider-error state for those features.
- **FR-008**: The naming convention MUST be `SPORTS_BOARD_<APP_KEY_NAME>` in `secrets.age` mapped to `<APP_KEY_NAME>` on the server. For example, the app reads `APIFOOTBALL_KEY`; the ops-hub secret name is `SPORTS_BOARD_APIFOOTBALL_KEY`. This prefix prevents collisions with other projects' secrets in the same vault.
- **FR-009**: A rotation (value change with no name change) MUST require exactly one diff in `ops-hub/secrets/secrets.age` and zero diffs in the sports-board source repo.
- **FR-010**: Adding a brand-new credential MUST require updates in exactly three places: `ops-hub/secrets/secrets.age` (the value), `ops-hub/deploy/sports-board/deploy.sh` (the `ENV_MAP` row), and the sports-board source code that reads `os.environ[<KEY>]` (the consumer). See contracts/secrets-pipeline.md for the canonical add-checklist.

### Non-Functional Requirements

- **NFR-001**: Re-rendering `.env` on the server and restarting gunicorn MUST complete in under 30 seconds end-to-end for an operator on a typical home broadband connection — measured against the existing 7-step deploy pipeline.
- **NFR-002**: A missing or corrupt age key on the deploy machine MUST fail loudly (exit non-zero, clear message) rather than silently shipping an empty `.env`.
- **NFR-003**: The contract MUST work on macOS bash 3.2 (no associative arrays, no `mapfile`) so it stays runnable from a vanilla Mac without extra dependencies.

### Key Entities

- **Secret**: A `KEY=VALUE` pair, identified by `KEY`, stored encrypted in `secrets.age`, with `KEY` prefixed `SPORTS_BOARD_` for project namespacing.
- **EnvMap entry**: A `"<DEST_KEY>:<SRC_KEY>"` string inside `deploy.sh`'s `ENV_MAP` array, mapping a `secrets.age` entry to the env var name the application expects.
- **Rendered env file**: `/opt/sports-board/.env` on the production server — the only file the systemd unit reads.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Adding a brand-new API key to production takes ≤ 5 minutes wall-clock from the operator deciding to add it to the value being live in a request handler.
- **SC-002**: A rotation of an existing key requires editing one file in one repository (`ops-hub/secrets/secrets.age` via `ops secrets edit`) and running one command (`bash ~/ops-hub/deploy/sports-board/deploy.sh`).
- **SC-003**: A fresh Tencent VM with only `ssh ubuntu@…` access and a working Caddy reaches a healthy `/health` after exactly one `deploy.sh` invocation.
- **SC-004**: A search for plaintext API keys across the sports-board repository returns zero matches (`git grep -nE "(^|[^A-Z_])(APIFOOTBALL_KEY|DEEPSEEK_API_KEY|ODDS_API_KEYS)=[a-zA-Z0-9]"` finds nothing tracked).
- **SC-005**: A `grep -r` over the dist build output (`dist/`) finds no credential value — keys never reach the browser.
