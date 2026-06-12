CREATE TABLE IF NOT EXISTS polymarket_events (
    id TEXT PRIMARY KEY,
    slug TEXT,
    title TEXT,
    status TEXT NOT NULL DEFAULT 'not_implemented',
    source_record_id TEXT,
    updated_at TEXT,
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS polymarket_markets (
    id TEXT PRIMARY KEY,
    event_id TEXT,
    condition_id TEXT,
    slug TEXT,
    question TEXT,
    outcomes TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'not_implemented',
    source_record_id TEXT,
    updated_at TEXT,
    FOREIGN KEY(event_id) REFERENCES polymarket_events(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS polymarket_token_price_snapshots (
    id TEXT PRIMARY KEY,
    market_id TEXT,
    token_id TEXT,
    price REAL,
    captured_at TEXT,
    source_record_id TEXT,
    FOREIGN KEY(market_id) REFERENCES polymarket_markets(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS market_mapping_candidates (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_id TEXT NOT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT,
    confidence REAL NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '{}',
    auto_merged INTEGER NOT NULL DEFAULT 0
);
