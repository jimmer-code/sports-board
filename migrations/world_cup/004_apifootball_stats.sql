CREATE TABLE IF NOT EXISTS apifootball_player_stats (
    id TEXT PRIMARY KEY,
    fixture_api_id INTEGER NOT NULL,
    team_api_id INTEGER NOT NULL,
    team_name TEXT NOT NULL,
    player_api_id INTEGER NOT NULL,
    player_name TEXT NOT NULL,
    position TEXT,
    jersey_number INTEGER,
    minutes_played INTEGER,
    rating TEXT,
    captain INTEGER NOT NULL DEFAULT 0,
    substitute INTEGER NOT NULL DEFAULT 0,
    stats_json TEXT NOT NULL DEFAULT '{}',
    fetched_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_apifootball_stats_fixture ON apifootball_player_stats(fixture_api_id);
CREATE INDEX IF NOT EXISTS idx_apifootball_stats_player ON apifootball_player_stats(fixture_api_id, player_api_id);
