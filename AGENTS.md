## Local Data Policy

- Local SportsBoard runs must use real provider data. Do not add reusable demo
  schedules or fixture caches under `data/`, `cache/`, or project docs.
- Test-only synthetic payloads may live inside test code.

## Production Deploy

Canonical deployment assets and credentials live in the private `ops-hub`
repository under `deploy/sports-board/` and `secrets/secrets.age`.

Never hand-edit `/opt/sports-board/.env` on the production VM and never commit a
credential value to this repository.

## 运维登记

- ops-hub 登记名：`sports-board`（`~/ops-hub/portfolio.yaml`，查看用 `ops info sports-board`）
- ops-hub 运维说明：[`~/ops-hub/deploy/sports-board/SOURCE.md`](/Users/jimmymacmini/ops-hub/deploy/sports-board/SOURCE.md)
- 本仓库负责构建、部署步骤和服务内部结构；ops-hub 负责部署在哪台机器、域名、探活和上线/退役记录。两边互相指路，不复制对方的内容。
- 改了部署方式、服务名、端口、域名或数据路径后，同步更新上面的 ops-hub 登记和说明，再在 ops-hub 里运行 `ops docs` 检查。
