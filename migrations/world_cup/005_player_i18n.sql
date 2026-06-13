-- Player name internationalization cache.
--
-- We resolve English/Latin player names from API-Football to a Simplified
-- Chinese display name via Wikidata. Lookups are cached forever — player
-- names don't change, and even a definitive "no Chinese label exists" answer
-- is worth caching to avoid retrying the same fruitless Wikidata search.

CREATE TABLE IF NOT EXISTS player_name_i18n (
    player_api_id INTEGER PRIMARY KEY,        -- API-Football player ID (stable across fixtures)
    english_name TEXT NOT NULL,                -- Source name we searched with
    zh_name TEXT,                              -- Resolved Simplified Chinese name, or NULL if not found
    wikidata_qid TEXT,                         -- Wikidata QID we resolved to, or NULL
    fetched_at TEXT NOT NULL                   -- ISO timestamp of last lookup
);

CREATE INDEX IF NOT EXISTS idx_player_i18n_english
    ON player_name_i18n(english_name);
