CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    checksum TEXT NOT NULL,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sync_runs (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    scope TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    error_code TEXT,
    error_message TEXT,
    records_seen INTEGER NOT NULL DEFAULT 0,
    records_inserted INTEGER NOT NULL DEFAULT 0,
    records_updated INTEGER NOT NULL DEFAULT 0,
    records_deleted INTEGER NOT NULL DEFAULT 0,
    records_unchanged INTEGER NOT NULL DEFAULT 0,
    quota_remaining TEXT,
    quota_reset_at TEXT,
    rate_limit_policy TEXT,
    request_count INTEGER NOT NULL DEFAULT 0,
    payload_hashes TEXT NOT NULL DEFAULT '[]'
);

CREATE INDEX IF NOT EXISTS idx_sync_runs_provider_scope_started
ON sync_runs(provider, scope, started_at DESC);

CREATE TABLE IF NOT EXISTS source_records (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    retrieval_method TEXT NOT NULL,
    sync_cadence TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    source_updated_at TEXT,
    expires_at TEXT,
    freshness TEXT NOT NULL,
    confidence TEXT NOT NULL,
    raw_payload_hash TEXT,
    sync_run_id TEXT,
    notes TEXT,
    FOREIGN KEY(sync_run_id) REFERENCES sync_runs(id)
);

CREATE INDEX IF NOT EXISTS idx_source_records_provider_fetched
ON source_records(provider, fetched_at DESC);
