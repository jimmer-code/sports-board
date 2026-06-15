# Score Prediction Archive — How It Works, How It Breaks

Quick-reference for the next operator/AI working on the World Cup score
prediction pipeline. If you're debugging "the prediction accuracy stat
is 0% again" or "this match shows no pre-match archive", start here.

## What an "archive" is

A `score_prediction_archives` row is the **pre-match prediction** for a
finished match, snapshotted at the moment `persist_prediction_result`
writes the result. It's the row the UI shows side-by-side with the real
score in the gold trophy card and the per-match `WorldCupFinalScoreNotice`.

| Field | Meaning |
|---|---|
| `predicted_score_label` | "2-1" — the AI's primary pick |
| `predicted_source` | `ai_judgement` (real DeepSeek call), `deterministic_baseline` (Poisson only, AI unavailable), `no_odds_synthetic_backfill` (one-off, see below) |
| `ai_status` | `ready` / `not_configured` / `no_odds_baseline` |
| `prediction_snapshot` | full JSON of the prediction for replay |

The archive is **idempotent on `(match_id, input_hash)`** — re-running
the prediction for the same match with the same inputs (odds, lineups,
team profiles) updates the existing row instead of creating a duplicate.
That's why the auto-predict script can run every 10 minutes without
spamming the table.

## The call chain

```
ESPN schedule (every 1s when frontend hit)
  → record_schedule_response() → upsert world_cup_matches / bookmaker_odds_snapshots
  → bookmaker_market_priors

prediction_for_match(match_id)             [user click or auto-predict]
  → build_model_inputs()  (odds + lineups + profiles + polymarket)
  → _prepare_prediction() (Poisson → primary scoreline + alternatives)
  → source_constrained_score_judgement()   (DeepSeek)
  → persist_prediction_result()
      ↳ archive_score_prediction()  ← archives are written HERE
```

The archive write is **inside** the result-persist path. There is no
separate "write archive" call from anywhere. If a prediction never ran
for a match, there is no archive, full stop.

## "Pre-match" semantics

`predicted_score_label` is the AI's pick **at the time of prediction**,
not at kickoff. In practice this means:

- The auto-predict timer (see below) calls `prediction_for_match()`
  for matches in `[now+30min, now+6h]`. Each call uses the **current
  snapshot** of bookmaker odds, confirmed lineups, and Polymarket
  signals — not a frozen pre-kickoff value.
- If a pre-kickoff call's `input_hash` differs from a post-kickoff call
  (because the API-Football retirement removed lineup data, or odds
  shifted), the archive is updated to the new pick. Old archives are
  not kept.
- For the **tournament-opening matches** that had no bookmaker odds
  at kickoff (wc-760414, wc-760415), the backfill script synthesizes
  a neutral prior (46/27/27) and writes the archive with
  `predicted_source=no_odds_synthetic_backfill`. These are
  distinguishable from real AI predictions in stats and logs.

## The "0% accuracy" failure mode

If `PredictionStats` shows 0% exact-score accuracy, the most common
cause is **missing archives**, not bad predictions. The
`/api/world-cup/prediction-archives?finalOnly=1` endpoint only returns
matches that have an archive; if the count drops, the denominator
shifts and the rate swings.

Diagnose:

```python
from wc_database import get_connection, list_matches, initialize_database
initialize_database()
with get_connection() as conn:
    finals = list_matches(conn, to_date="2026-06-30")
    finals = [m for m in finals if m.get("status") == "final"]
    no_archive = [m["id"] for m in finals
                  if not m.get("predictionArchive", {}).get("archive")]
    print(f"{len(no_archive)} final matches without archive:", no_archive)
```

If `no_archive` is non-empty, run the backfill script
(see "Operational recipes" below) — it covers both "had pre-match
odds" and "no odds at all" cases.

Other causes (in increasing rarity):

1. **Auto-predict timer not running.** Check
   `systemctl status sports-board-auto-predict.timer` on the VM.
   The timer must be enabled and last-active within 20 minutes.
2. **Match added to DB after kickoff.** ESPN sometimes backfills
   matches. The auto-predict timer only looks at the next 6h window.
3. **The Odds API was down** and the bookmaker_market_priors row is
   missing — `prediction_for_match` returns `data_insufficient`,
   which by design does **not** archive (see
   `wc_predictions.py:1261`).

## Auto-predict timer (the "it just works" path)

`python3 -m wc_jobs run predict:upcoming` is the shared local entry
point for upcoming prediction generation. The legacy
`scripts/auto_predict_upcoming.py` filename remains callable for old
timers, but it delegates to the same `wc_jobs` task. The task:

1. Finds matches in `status='upcoming' AND start_time_utc IN (now+30min, now+6h)`.
2. Filters out matches that already have an archive or a live
   `status=ok` prediction (cache hit → no AI call).
3. Calls `prediction_for_match()` for the rest, up to **8 per run**
   (so a 10-tick burst of simultaneous kickoffs can't blow the
   DeepSeek quota).
4. Archives are written automatically inside `persist_prediction_result`.

Default window: 30min..6h before kickoff. Override with
`--window-start-min` / `--window-end-min` for ad-hoc backfills.

Manual trigger (operator escape hatch):

```bash
# On the VM
cd /opt/sports-board
.venv/bin/python3 scripts/auto_predict_upcoming.py --dry-run \
  --window-start-min 0 --window-end-min 1440    # preview, no AI calls
.venv/bin/python3 -m wc_jobs run predict:upcoming \
  --window-start-min 0 --window-end-min 1440    # actually run
```

## Backfill script (the "fix history" path)

`python3 -m wc_jobs run predict:backfill` is the active shared entry
point for matches that never got predicted before becoming final. The
legacy `scripts/backfill_missing_archives.py` filename remains callable,
but its active/default path delegates to the provider-backed `wc_jobs`
task.

The active backfill task handles:

- **Pre-match odds available** (the match was scheduled, The Odds API
  had data, but no one called `prediction_for_match` before kickoff):
  uses the pre-kickoff bookmaker_market_priors row, runs the full
  pipeline (Poisson + DeepSeek), writes a real archive.

If a final match lacks real historical provider-derived inputs, the
active task returns an unavailable/skipped result. It does not create a
synthetic no-odds archive.

Idempotent. Already-archived matches are skipped. Use it whenever the
auto-predict timer was down for an extended period, or when a new
competition/format is added with no historical archives.

```bash
.venv/bin/python3 -m wc_jobs run predict:backfill --dry-run
.venv/bin/python3 -m wc_jobs run predict:backfill
```

## Sources and "ai" markers — what to trust

The `predicted_source` and `ai_status` fields tell you what kind of
prediction you're looking at:

| source | ai_status | trustworthy? | Notes |
|---|---|---|---|
| `ai_judgement` | `ready` | yes | DeepSeek produced a final pick |
| `deterministic_baseline` | `not_configured` | mostly | DeepSeek was down or refused; Poisson baseline + no AI rewrite |
| `no_odds_synthetic_backfill` | `no_odds_baseline` | no | Legacy one-off historical archive only. It is not an active `predict:backfill` task and should be excluded from headline accuracy. |

If you want "true AI accuracy", filter the archives to
`predicted_source='ai_judgement'` before computing rates.

## Things that are intentionally NOT here

- **API-Football**. Retired in commit `d7629ef` ("replace API-Football
  with public match data"). The `/api/world-cup/matches/<id>/apifootball`
  endpoint returns 404. `wc_apifootball.py` is deleted. `squadReference`
  is the replacement for pre-match squad data. Don't reintroduce
  API-Football — the `APIFOOTBALL_KEY` row in `ops-hub/secrets.age` is
  historical and not used.
- **Injuries**. There's no reliable free data source. The frontend
  shows `"未知"` for `availability.status` until someone wires up a
  paid source (Opta, etc.). Plan to keep it that way for free-tier.
- **Per-player technical stats**. Gone with API-Football. The
  `playerStats` UI section is not rendered.

## If you change anything here

- **Adjusting the auto-predict window** → update the timer
  `OnBootSec` / `OnUnitActiveSec` in
  `ops-hub/deploy/sports-board/sports-board-auto-predict.timer`,
  not just the script default. The default is the fallback when the
  service is run by hand.
- **Adding a new competition that needs archives** → run the backfill
  once with a wide `--window-end-min` after the first matches finish.
- **Changing the "8 per run" cap** → the cap is in
  `auto_predict_upcoming.py:DEFAULT_MAX_PER_RUN`. Lower it if you're
  hitting DeepSeek rate limits, raise it only after confirming the
  upstream quota can absorb a 10× burst.
