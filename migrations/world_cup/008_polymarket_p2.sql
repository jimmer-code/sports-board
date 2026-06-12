ALTER TABLE polymarket_events ADD COLUMN polymarket_event_id TEXT;
ALTER TABLE polymarket_events ADD COLUMN description TEXT;
ALTER TABLE polymarket_events ADD COLUMN category TEXT;
ALTER TABLE polymarket_events ADD COLUMN start_date TEXT;
ALTER TABLE polymarket_events ADD COLUMN end_date TEXT;
ALTER TABLE polymarket_events ADD COLUMN active INTEGER NOT NULL DEFAULT 0;
ALTER TABLE polymarket_events ADD COLUMN closed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE polymarket_events ADD COLUMN archived INTEGER NOT NULL DEFAULT 0;
ALTER TABLE polymarket_events ADD COLUMN liquidity REAL;
ALTER TABLE polymarket_events ADD COLUMN volume REAL;
ALTER TABLE polymarket_events ADD COLUMN open_interest REAL;
ALTER TABLE polymarket_events ADD COLUMN updated_at_source TEXT;
ALTER TABLE polymarket_events ADD COLUMN raw_event_hash TEXT;

ALTER TABLE polymarket_markets ADD COLUMN polymarket_market_id TEXT;
ALTER TABLE polymarket_markets ADD COLUMN question_id TEXT;
ALTER TABLE polymarket_markets ADD COLUMN clob_token_ids TEXT NOT NULL DEFAULT '[]';
ALTER TABLE polymarket_markets ADD COLUMN outcome_prices TEXT NOT NULL DEFAULT '[]';
ALTER TABLE polymarket_markets ADD COLUMN market_category TEXT NOT NULL DEFAULT 'other';
ALTER TABLE polymarket_markets ADD COLUMN sports_market_type TEXT;
ALTER TABLE polymarket_markets ADD COLUMN liquidity REAL;
ALTER TABLE polymarket_markets ADD COLUMN volume REAL;
ALTER TABLE polymarket_markets ADD COLUMN active INTEGER NOT NULL DEFAULT 0;
ALTER TABLE polymarket_markets ADD COLUMN closed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE polymarket_markets ADD COLUMN accepting_orders INTEGER;
ALTER TABLE polymarket_markets ADD COLUMN end_date TEXT;
ALTER TABLE polymarket_markets ADD COLUMN last_update TEXT;
ALTER TABLE polymarket_markets ADD COLUMN raw_market_hash TEXT;

ALTER TABLE polymarket_token_price_snapshots ADD COLUMN outcome_label TEXT;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN best_bid REAL;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN best_ask REAL;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN midpoint REAL;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN spread REAL;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN last_trade_price REAL;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN orderbook_hash TEXT;
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN price_history_summary TEXT NOT NULL DEFAULT '{}';
ALTER TABLE polymarket_token_price_snapshots ADD COLUMN status TEXT NOT NULL DEFAULT 'unknown';

ALTER TABLE market_mapping_candidates ADD COLUMN market_category TEXT;
ALTER TABLE market_mapping_candidates ADD COLUMN status TEXT NOT NULL DEFAULT 'candidate';
ALTER TABLE market_mapping_candidates ADD COLUMN created_at TEXT;
ALTER TABLE market_mapping_candidates ADD COLUMN reviewed_at TEXT;

CREATE INDEX IF NOT EXISTS idx_polymarket_events_slug ON polymarket_events(slug);
CREATE INDEX IF NOT EXISTS idx_polymarket_markets_event ON polymarket_markets(event_id);
CREATE INDEX IF NOT EXISTS idx_polymarket_markets_category ON polymarket_markets(market_category);
CREATE INDEX IF NOT EXISTS idx_polymarket_snapshots_market ON polymarket_token_price_snapshots(market_id, captured_at DESC);
CREATE INDEX IF NOT EXISTS idx_mapping_candidates_target ON market_mapping_candidates(target_type, target_id, confidence DESC);
