CREATE TABLE IF NOT EXISTS match_event_snapshots (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_match_id TEXT,
    events TEXT NOT NULL DEFAULT '[]',
    top_players TEXT NOT NULL DEFAULT '{}',
    player_stats TEXT NOT NULL DEFAULT '{}',
    metadata TEXT NOT NULL DEFAULT '{}',
    source_record_id TEXT,
    fetched_at TEXT NOT NULL,
    freshness TEXT NOT NULL DEFAULT 'fresh',
    confidence TEXT NOT NULL DEFAULT 'medium',
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE INDEX IF NOT EXISTS idx_match_event_snapshots_match
ON match_event_snapshots(match_id, fetched_at DESC);
