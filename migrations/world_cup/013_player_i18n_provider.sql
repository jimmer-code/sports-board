-- Provider-agnostic player name i18n cache.
--
-- The original 005_player_i18n.sql keyed the cache on `player_api_id INTEGER`,
-- which only supported the API-Football provider. We now resolve Chinese
-- names for FotMob players too, whose IDs are strings (e.g. "987654").
-- We also accept multiple providers, so the cache is keyed on the pair
-- (provider, player_id).
--
-- This migration drops the old table and recreates it with the new schema.
-- Any cached lookups from the API-Football era are intentionally discarded —
-- the API-Football code path has been removed and the data has no callers.

DROP TABLE IF EXISTS player_name_i18n;

CREATE TABLE IF NOT EXISTS player_name_i18n (
    provider TEXT NOT NULL,                    -- 'fotmob' | 'apifootball' | …
    player_id TEXT NOT NULL,                   -- provider-specific player ID
    english_name TEXT NOT NULL,                -- Source name we searched with
    zh_name TEXT,                              -- Resolved Simplified Chinese name, or NULL if not found
    wikidata_qid TEXT,                         -- Wikidata QID we resolved to, or NULL
    fetched_at TEXT NOT NULL,                  -- ISO timestamp of last lookup
    PRIMARY KEY (provider, player_id)
);

CREATE INDEX IF NOT EXISTS idx_player_i18n_english
    ON player_name_i18n(english_name);
