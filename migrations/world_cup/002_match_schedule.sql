CREATE TABLE IF NOT EXISTS world_cup_teams (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    short_name TEXT,
    country_code TEXT,
    aliases TEXT NOT NULL DEFAULT '[]',
    fifa_id TEXT,
    espn_id TEXT,
    provider_ids TEXT NOT NULL DEFAULT '{}',
    group_name TEXT,
    qualification_status TEXT NOT NULL DEFAULT 'unknown',
    active INTEGER NOT NULL DEFAULT 1,
    source_record_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS world_cup_team_aliases (
    team_id TEXT NOT NULL,
    alias TEXT NOT NULL,
    PRIMARY KEY(team_id, alias),
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id)
);

CREATE TABLE IF NOT EXISTS world_cup_matches (
    id TEXT PRIMARY KEY,
    fifa_match_id TEXT,
    espn_event_id TEXT,
    provider_ids TEXT NOT NULL DEFAULT '{}',
    stage TEXT,
    group_name TEXT,
    venue TEXT,
    city TEXT,
    start_time_utc TEXT,
    start_time_local TEXT,
    timezone TEXT,
    status TEXT NOT NULL DEFAULT 'unknown',
    home_team_id TEXT,
    away_team_id TEXT,
    home_score INTEGER,
    away_score INTEGER,
    winner_team_id TEXT,
    headline TEXT,
    data_health TEXT NOT NULL DEFAULT 'unknown',
    source_record_id TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(home_team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(away_team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS world_cup_match_teams (
    match_id TEXT NOT NULL,
    team_id TEXT NOT NULL,
    side TEXT NOT NULL,
    mapping_confidence TEXT NOT NULL DEFAULT 'high',
    mapping_evidence TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY(match_id, team_id, side),
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id)
);
