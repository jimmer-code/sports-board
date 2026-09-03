## Local Data Policy

- Local SportsBoard runs must use real provider data. Do not add reusable demo
  schedules or fixture caches under `data/`, `cache/`, or project docs.
- Test-only synthetic payloads may live inside test code.

## Production Deploy

Canonical deployment assets and credentials live in the private `ops-hub`
repository under `deploy/sports-board/` and `secrets/secrets.age`.

Never hand-edit `/opt/sports-board/.env` on the production VM and never commit a
credential value to this repository.
