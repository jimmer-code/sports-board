# Research: SportsBoard Baseline Migration

## Decision: Treat the existing implementation as the baseline source of truth

**Rationale**: The user stated that the project is already completed and should be migrated into Spec Kit. Regenerating a greenfield plan would create false tasks and risk undoing existing work.

**Alternatives considered**: Rebuild from generated tasks; rejected because the current application already has working Flask routes, Vite frontend assets, external data normalization, and cache behavior.

## Decision: Document Flask plus Vite React as the current stack

**Rationale**: `README.md`, `package.json`, `vite.config.js`, and `server.py` show that the project builds a Vite React frontend into `dist/` and serves it from Flask, with `public/` as a fallback. This differs from the older `sports-board-plan-v2.md` note about CDN React, so current code wins.

**Alternatives considered**: Preserve the older CDN-only plan; rejected because it no longer matches the implementation.

## Decision: Keep `/api/schedule` as the central external contract

**Rationale**: The frontend fetches `/api/schedule?days=3`, and `README.md` documents this endpoint as the data access contract. Baseline contracts should center on the endpoint the app already uses.

**Alternatives considered**: Create separate contracts per upstream sports source; rejected because upstream source formats are implementation details and the app exposes a normalized schedule contract.

## Decision: Use smoke/build validation as the baseline test strategy

**Rationale**: No dedicated test suite currently exists. The README already lists realistic validation commands: Python syntax checks, dependency import checks, npm build, health endpoint, schedule endpoint, and static asset checks.

**Alternatives considered**: Invent a full automated test suite during migration; rejected because that would add new project scope beyond baseline migration.

## Decision: Capture cache behavior as a first-class baseline concern

**Rationale**: `schedule_response_cache.py`, `sports_sources.py`, and `cache_maintenance.py` include whole-response stale-while-revalidate caching, source data cache, inflight refresh de-duplication, and pruning. These behaviors materially affect reliability and should be documented.

**Alternatives considered**: Treat caching as an implementation detail; rejected because the API response exposes cache metadata and users/operators need to understand freshness.
