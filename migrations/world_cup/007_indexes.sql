CREATE INDEX IF NOT EXISTS idx_world_cup_matches_start ON world_cup_matches(start_time_utc);
CREATE INDEX IF NOT EXISTS idx_world_cup_matches_status ON world_cup_matches(status);
CREATE INDEX IF NOT EXISTS idx_world_cup_matches_teams ON world_cup_matches(home_team_id, away_team_id);
CREATE INDEX IF NOT EXISTS idx_bookmaker_odds_match ON bookmaker_odds_snapshots(match_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_bookmaker_priors_match ON bookmaker_market_priors(match_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_prediction_results_match ON score_prediction_results(match_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_team_strength_current ON team_strength_profiles(team_id, valid_from DESC);
