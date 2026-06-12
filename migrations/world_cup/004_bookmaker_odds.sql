CREATE TABLE IF NOT EXISTS bookmaker_odds_snapshots (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    bookmaker_key TEXT,
    bookmaker_name TEXT,
    market_type TEXT NOT NULL,
    market_key TEXT NOT NULL,
    outcomes TEXT NOT NULL,
    captured_at TEXT NOT NULL,
    source_updated_at TEXT,
    freshness TEXT NOT NULL DEFAULT 'unknown',
    source_record_id TEXT,
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS bookmaker_market_priors (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    market_type TEXT NOT NULL,
    probabilities TEXT NOT NULL,
    source_record_id TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);
