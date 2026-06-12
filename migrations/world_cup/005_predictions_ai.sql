CREATE TABLE IF NOT EXISTS prediction_model_input_sets (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    model_version TEXT NOT NULL,
    input_hash TEXT NOT NULL,
    inputs TEXT NOT NULL,
    source_record_ids TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id)
);

CREATE TABLE IF NOT EXISTS score_prediction_results (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    input_set_id TEXT NOT NULL,
    status TEXT NOT NULL,
    result TEXT NOT NULL,
    warnings TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    expires_at TEXT,
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(input_set_id) REFERENCES prediction_model_input_sets(id)
);

CREATE TABLE IF NOT EXISTS ai_analysis_cache_entries (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    prediction_result_id TEXT,
    provider TEXT,
    model TEXT,
    input_version_hash TEXT NOT NULL,
    explanation_text TEXT,
    structured_output TEXT NOT NULL DEFAULT '{}',
    safety_status TEXT NOT NULL,
    source_record_id TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(prediction_result_id) REFERENCES score_prediction_results(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);
