# Implementation Plan: SportsBoard Baseline Migration

**Branch**: `001-baseline-speckit` | **Date**: 2026-06-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-baseline-speckit/spec.md`

**Note**: This is a baseline migration plan for an already completed project. It documents the current implementation and validation path; it does not redesign or rebuild SportsBoard.

## Summary

Migrate the existing SportsBoard application into Spec Kit by documenting its current product behavior, implementation structure, data contracts, validation commands, and baseline follow-up tasks. The technical approach is to treat the existing Flask service, Vite React frontend, Python data normalization modules, and file-based caches as the source of truth.

## Technical Context

**Language/Version**: Python 3.11+ expected for `zoneinfo` support; Node.js/npm for Vite build; browser-based JavaScript for the frontend

**Primary Dependencies**: Flask 3.x, httpx, React 18, React DOM 18, Vite 6, @vitejs/plugin-react

**Storage**: Local JSON files under `cache/`, ignored by git and pruned after 7 days

**Testing**: The baseline uses `python3 -m py_compile`, `python3 -m unittest`, `npm run build`, `/health`, `/api/schedule`, and static asset smoke checks.

**Target Platform**: Local web dashboard served by Python on macOS/Linux-like environments; Vite dev server is available for frontend-only development

**Project Type**: Web application with a local backend service and frontend dashboard

**Performance Goals**: Cached schedule responses should return immediately from local files. External source fetches are bounded by 10 second HTTP timeout and parallel source/day fetch workers. Live schedules refresh more frequently than non-live schedules.

**Constraints**: Support a 1 to 7 day query range. Default dashboard view requests 3 days. Default timezone is `Asia/Shanghai`. Before 05:00 in the selected timezone, the sports slate treats the previous calendar date as today. Cache retention is 7 days.

**Scale/Scope**: Single local-user dashboard, four default sports (`nba`, `mlb`, `tennis`, `f1`), optional NHL support in the data layer, and one schedule API endpoint plus health/static routes.

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

The current `.specify/memory/constitution.md` is still the default placeholder template and contains no enforceable project-specific MUST or SHOULD statements. No constitution violations are identified for this baseline migration.

Post-design re-check: PASS. Generated artifacts document the existing system without adding scope or conflicting with any active constitution principle.

## Project Structure

### Documentation (this feature)

```text
specs/001-baseline-speckit/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   └── api-schedule.md
├── checklists/
│   └── requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
server.py                    # Flask entrypoint, API routes, static serving
sports_sources.py            # External source fetch, normalization, source cache
schedule_response_cache.py   # Whole-response stale-while-revalidate cache
cache_maintenance.py         # Cache pruning
requirements.txt             # Python dependencies
package.json                 # npm scripts and frontend dependencies
vite.config.js               # Vite build and dev proxy
index.html                   # Vite HTML entry
src/
├── main.jsx                 # React bootstrap and initial theme setup
├── metadata.jsx             # Sport and team metadata for UI rendering
├── theme.css                # Theme variables
├── variant-d.css            # Dashboard styles
├── variant-d.jsx            # Dashboard UI and interaction logic
├── detail-panel.jsx         # Lazy-loaded event detail panel
└── shared-helpers.jsx       # Shared display and localization helpers
```

**Structure Decision**: Keep the repository-root Flask service and the single maintained Vite frontend under `src/`. Direct Flask and production runs serve the built `dist/` output.

## Complexity Tracking

No constitution violations require justification.
