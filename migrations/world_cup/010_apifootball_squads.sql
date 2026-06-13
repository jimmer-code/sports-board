CREATE TABLE IF NOT EXISTS team_squad_snapshots (
    id TEXT PRIMARY KEY,
    team_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_team_id TEXT,
    provider_team_name TEXT,
    players TEXT NOT NULL DEFAULT '[]',
    player_count INTEGER NOT NULL DEFAULT 0,
    source_record_id TEXT,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    freshness TEXT NOT NULL DEFAULT 'fresh',
    confidence TEXT NOT NULL DEFAULT 'medium',
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE INDEX IF NOT EXISTS idx_team_squad_snapshots_team
    ON team_squad_snapshots(team_id, fetched_at DESC);

CREATE INDEX IF NOT EXISTS idx_team_squad_snapshots_provider_team
    ON team_squad_snapshots(provider, provider_team_id);
