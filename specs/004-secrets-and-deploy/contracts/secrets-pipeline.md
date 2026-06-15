# Contract: Sports-Board Secrets Pipeline

## Scope

Defines the naming, storage, transport, and lifecycle rules that any operator or agent MUST follow when introducing, rotating, or consuming a sports-board API credential. This contract spans two repositories (`ops-hub` and `sports-board`) and three machines (operator's Mac, Tencent production VM, browser — but the browser must never see a credential).

## Authority

This contract is the source of truth. Any deviation observed in code, in `secrets.age`, in `deploy.sh`, or in production env state is a bug. The remediation order is always: fix the offending artifact to match this contract, never relax this contract to match the artifact.

## Superseded

API-Football was retired in commit `d7629ef`. The `APIFOOTBALL_KEY` references in the env-var table (line ~26), the key-rotation example (line ~46-48), the API-Football-specific verification check (line ~120), and the failure-mode entries for `APIFOOTBALL_KEYS` (line ~139, 140) are historical. The `DEEPSEEK_*` and `ODDS_API_*` rows remain the active contract. New keys for any provider should follow the same `SPORTS_BOARD_<APP_KEY_NAME>` → `<APP_KEY_NAME>` naming rule.

## Naming Convention

### In `ops-hub/secrets/secrets.age`

```
SPORTS_BOARD_<APP_ENV_KEY_NAME>=<value>
```

- The `SPORTS_BOARD_` prefix is MANDATORY. It namespaces credentials in the shared cross-project vault so that, e.g., a project-wide `DEEPSEEK_API_KEY` rotation does not silently touch sports-board's key.
- `<APP_ENV_KEY_NAME>` MUST match the name the application reads, with no transformation other than the prefix.

Examples:

| Application reads | Vault stores |
|---|---|
| `os.environ["APIFOOTBALL_KEY"]` | `SPORTS_BOARD_APIFOOTBALL_KEY` |
| `os.environ["DEEPSEEK_API_KEY"]` | `SPORTS_BOARD_DEEPSEEK_API_KEY` |
| `os.environ["ODDS_API_KEYS"]` | `SPORTS_BOARD_ODDS_API_KEYS` |

### In `ops-hub/deploy/sports-board/deploy.sh`

```bash
ENV_MAP=(
    "<APP_ENV_KEY_NAME>:SPORTS_BOARD_<APP_ENV_KEY_NAME>"
    ...
)
```

- One entry per credential the application reads.
- LHS (before `:`) is exactly what the app reads via `os.environ.get(...)`.
- RHS (after `:`) is exactly the secret key as stored in `secrets.age`.

### In `sports-board` application code

```python
key = os.environ.get("APIFOOTBALL_KEY")
if not key:
    raise RuntimeError("No API-Football key configured (set APIFOOTBALL_KEY or APIFOOTBALL_KEYS)")
```

- The application code MUST NOT know about the `SPORTS_BOARD_` prefix. That indirection lives entirely in the pipeline.
- The application code MUST NOT read `.env` directly except through the `_load_local_env()` helper at process boot.
- The application code MUST surface a real error (HTTP 5xx, structured error response) when a required credential is absent — never silently substitute fixtures or empty data, per the [Local Data Policy](../../../AGENTS.md).

## Lifecycle

### Add (new credential)

A net-new credential requires exactly three repo changes, in this order:

1. **`ops-hub/secrets/secrets.age`**: append `SPORTS_BOARD_<NAME>=<value>` via `ops secrets edit`. Commit to `ops-hub`.
2. **`ops-hub/deploy/sports-board/deploy.sh`**: append `"<NAME>:SPORTS_BOARD_<NAME>"` to the `ENV_MAP` list. Commit to `ops-hub`.
3. **`sports-board` application code**: introduce `os.environ.get("<NAME>")` at the consumer site. Commit to `sports-board`.

After all three commits land:

4. Run `bash ~/ops-hub/deploy/sports-board/deploy.sh`.
5. Verify with `ssh ubuntu@43.131.233.151 'sudo grep "^<NAME>=" /opt/sports-board/.env'`.

### Rotate (value change, no name change)

Exactly one repo change:

1. **`ops-hub/secrets/secrets.age`**: change the value via `ops secrets edit`. Commit to `ops-hub`.

Then `bash ~/ops-hub/deploy/sports-board/deploy.sh`. The previous value is overwritten in `/opt/sports-board/.env`; the previous gunicorn worker memory is recycled by `systemctl restart`.

### Remove (decommission a credential)

Two repo changes, in this order:

1. **`sports-board` application code**: delete every reference to `os.environ.get("<NAME>")`. Verify with `git grep <NAME>`. Commit.
2. **`ops-hub/deploy/sports-board/deploy.sh`**: delete the matching `ENV_MAP` row. Commit.

Optionally delete the entry from `secrets.age` via `ops secrets edit`. Keeping it is harmless (it just won't be rendered without an `ENV_MAP` row); deleting it lets the operator forget the key and any vendor invoice tied to it.

The order matters: removing the application reference first means a stale env var lingers in production for one deploy cycle (acceptable). Removing the `ENV_MAP` row first means the application reads `None` on the next deploy and may raise — never do that.

### Inspect

Always via the `ops` CLI:

```bash
ops secrets cat           # full decrypted vault (mask before sharing)
ops secrets get <NAME>    # one value, suitable for piping into other commands
```

Never `cat secrets.age` (binary), never decrypt to a long-lived plaintext file. `ops secrets edit` already routes through `mktemp` + `shred`.

## Storage and Encryption Rules

- **Storage**: `ops-hub/secrets/secrets.age` is the only acceptable persistent storage for production credentials. The file is committed to a private git repo.
- **Encryption**: `age` with two recipients listed in `ops-hub/secrets/recipients.txt` — the operator's Mac key and Tencent's root key. Both must be present at encryption time.
- **Decryption**: requires the recipient's private key at `~/.config/age/key.txt` (Mac) or `/root/.age/key.txt` (Tencent). Mode `0600`, owner-only.
- **Transit**: SSH only. The deploy script uses `rsync -e ssh`. Never HTTP, never email, never chat.
- **Production at rest**: `/opt/sports-board/.env`, mode `0600`, owner `ubuntu:ubuntu`. Readable only by `ubuntu` (whom gunicorn runs as) and root.
- **Production in process**: visible to `ubuntu` via `/proc/<pid>/environ` (readable only by the same uid or root). Acceptable.

## Forbidden Locations

A credential MUST NOT appear in any of the following, ever:

- `sports-board/.env` committed to git. The repo's `.gitignore` excludes `.env` and `.env.local`; verify with `git check-ignore .env`.
- `sports-board/dist/` or any browser-shipped JavaScript. The deploy builds `dist/` AFTER `.env` is rendered, but the application is structured so that no credential is referenced from frontend code.
- `sports-board/cache/` JSON files. Provider responses are cached; the request headers carrying credentials are not.
- Any markdown under `sports-board/docs/`, `sports-board/specs/`, or `sports-board/README.md`. Use placeholders (`<your-api-key>`, `***`, or `xxx`) instead.
- Log lines (`journalctl -u sports-board`). The application MUST NOT log credential values.
- Sync error messages returned to the frontend (`status: error`, `message: ...`). Provider errors may quote the upstream message; that message MUST NOT include the credential.

Verification: `git grep -nE "(APIFOOTBALL_KEY|DEEPSEEK_API_KEY|ODDS_API_KEYS)=[a-zA-Z0-9_-]{10,}"` against this repo must return zero matches at any commit.

## Runtime Loading Order

When the gunicorn worker imports `server.py`:

1. systemd sets the process environment from `EnvironmentFile=-/opt/sports-board/.env` and `Environment=` lines in the unit. This happens before Python starts.
2. `server.py` runs `_load_local_env()` which reads `./.env` and writes into `os.environ` only for keys not already present. Step 1's values therefore take precedence.
3. Module-level code in `wc_apifootball.py`, `wc_predictions.py`, `sports_sources.py` reads `os.environ.get(...)` at first call (lazily, via helper functions). The credential is bound at that moment.
4. On `systemctl restart`, the process is killed and the cycle repeats — picking up whatever values are in `/opt/sports-board/.env` at restart time.

This means: a credential change requires a process restart. The deploy script handles this via `systemctl restart` in step 5.

## Failure Modes and Required Behavior

| Failure | Required behavior |
|---|---|
| Required key absent at process start | Application starts; the affected endpoint returns HTTP 5xx with a structured error like `{"error":{"code":"provider_unavailable","message":"No API-Football key configured"}}` on first call. |
| Vendor rejects the key (401) | The application surfaces the upstream error code and message via the standard error envelope. No automatic fallback to fixtures. |
| Vendor rate-limits the key (429) | If multiple keys are configured (e.g. `APIFOOTBALL_KEYS` plural with comma-separated values), the client rotates to the next key. If all keys are exhausted, the application returns provider_quota_limited. |
| `secrets.age` cannot be decrypted on the deploy machine | `deploy.sh` step 3 fails the sanity gate (`grep -qE '^APIFOOTBALL_KEYS?='`) and aborts before any production change is made. |
| `/opt/sports-board/.env` is missing on a cold deploy | systemd starts the unit anyway because of `EnvironmentFile=-/opt/sports-board/.env` (leading dash). The application reports missing credentials on first use. |
| Operator hand-edits `/opt/sports-board/.env` directly | Drift. The next deploy overwrites the change. This is the intended behavior; the source of truth is `secrets.age`. |

## Audit Hooks (informal)

- Every `ops secrets edit` results in a `secrets.age` git diff. Inspect with `cd ~/ops-hub && git log -p secrets/secrets.age`.
- Every `deploy.sh` invocation appears in `systemctl status sports-board.service` as a restart timestamp.
- Every credential rotation MUST be accompanied by a commit message in `ops-hub` of the form `secrets(sports-board): rotate <KEY>` (no value, just the name).

## Trust Boundaries

```
                    laptop                  network                production VM             gunicorn process
                  ┌────────┐                                      ┌────────────┐             ┌───────────────┐
secrets.age ──┬─→ │ ops    │ ──→ render ──→ rsync -e ssh ──┬─→  /opt/sports-   │  ──systemd → │ /proc/<pid>/  │
              │   │ secrets│                                │     board/.env    │  start       │ environ       │
              │   │ get    │                                │     (mode 0600)   │              │ (uid ubuntu)  │
              │   └────────┘                                │  ┌─────────────┐  │              │               │
              │                                             └─→│ EnvFile=    │  │              │               │
              │                                                │ /opt/sports-│  │              │               │
              │   ★ encrypted at rest                          │ board/.env  │  │              │               │
              │   ★ decrypted in mktemp tmpfs                  └─────────────┘  │              │               │
              │   ★ shred'd after render                                        │              │               │
              │                                                                 │              │               │
              └───────────────────── git commit + push (encrypted) ─────────────┘              │               │
                                                                                               │ os.environ.   │
                                                                                               │ get("…")      │
                                                                                               └───────────────┘
```

Credentials cross trust boundaries exactly twice — laptop→VM via SSH-encrypted rsync, and VM→gunicorn process via systemd. Both legs are authenticated and unobservable to anyone outside the trust circle. There is no path from any credential to the browser; the application's `/dist/` bundle contains zero credential references and is verified by SC-005 in [spec.md](../spec.md).
