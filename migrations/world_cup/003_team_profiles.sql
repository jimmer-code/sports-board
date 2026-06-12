CREATE TABLE IF NOT EXISTS team_strength_profiles (
    id TEXT PRIMARY KEY,
    team_id TEXT NOT NULL,
    fifa_rank INTEGER,
    fifa_points REAL,
    elo_rating REAL,
    spi_rating REAL,
    recent_form_summary TEXT,
    recent_matches_count INTEGER,
    attack_strength REAL,
    defense_strength REAL,
    world_cup_history TEXT NOT NULL DEFAULT '{}',
    coverage_status TEXT NOT NULL DEFAULT 'unknown',
    source_record_id TEXT,
    valid_from TEXT NOT NULL,
    valid_until TEXT,
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS team_availability_reports (
    id TEXT PRIMARY KEY,
    team_id TEXT NOT NULL,
    match_id TEXT,
    player_name TEXT,
    player_id TEXT,
    status TEXT NOT NULL,
    reason TEXT,
    expected_return TEXT,
    impact_rating TEXT NOT NULL DEFAULT 'unknown',
    source_record_id TEXT,
    valid_from TEXT NOT NULL,
    valid_until TEXT,
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS team_lineup_snapshots (
    id TEXT PRIMARY KEY,
    team_id TEXT NOT NULL,
    match_id TEXT,
    lineup_type TEXT NOT NULL,
    formation TEXT,
    starters TEXT NOT NULL DEFAULT '[]',
    bench TEXT NOT NULL DEFAULT '[]',
    captain TEXT,
    source_record_id TEXT,
    confidence TEXT NOT NULL DEFAULT 'unknown',
    published_at TEXT,
    fetched_at TEXT NOT NULL,
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);

CREATE TABLE IF NOT EXISTS team_tactical_profiles (
    id TEXT PRIMARY KEY,
    team_id TEXT NOT NULL,
    match_id TEXT,
    formation_tendency TEXT,
    style_tags TEXT NOT NULL DEFAULT '[]',
    style_summary TEXT,
    source_record_id TEXT,
    coverage_status TEXT NOT NULL DEFAULT 'unknown',
    FOREIGN KEY(team_id) REFERENCES world_cup_teams(id),
    FOREIGN KEY(match_id) REFERENCES world_cup_matches(id),
    FOREIGN KEY(source_record_id) REFERENCES source_records(id)
);
