CREATE TABLE IF NOT EXISTS score_prediction_archives (
    id TEXT PRIMARY KEY,
    match_id TEXT NOT NULL,
    prediction_result_id TEXT,
    input_hash TEXT NOT NULL,
    model_version TEXT NOT NULL,
    ai_status TEXT NOT NULL,
    pick_type TEXT,
    predicted_score_label TEXT NOT NULL,
    predicted_home_goals INTEGER NOT NULL,
    predicted_away_goals INTEGER NOT NULL,
    predicted_source TEXT,
    generated_at TEXT NOT NULL,
    archived_at TEXT NOT NULL,
    prediction_snapshot TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(prediction_result_id) REFERENCES score_prediction_results(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_score_prediction_archives_input
    ON score_prediction_archives(match_id, input_hash);

CREATE INDEX IF NOT EXISTS idx_score_prediction_archives_match
    ON score_prediction_archives(match_id, archived_at DESC);
