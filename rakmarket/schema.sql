CREATE TABLE IF NOT EXISTS rakmarket_market_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS rakmarket_users (
    id BIGINT PRIMARY KEY,
    name TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    balance BIGINT NOT NULL DEFAULT 0 CHECK (balance >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS rakmarket_listings (
    id BIGSERIAL PRIMARY KEY,
    seller_id BIGINT NOT NULL REFERENCES rakmarket_users(id),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    server TEXT NOT NULL,
    nickname TEXT NOT NULL,
    level INTEGER NOT NULL CHECK (level > 0),
    game_money BIGINT NOT NULL CHECK (game_money >= 0),
    price BIGINT NOT NULL CHECK (price > 0),
    status TEXT NOT NULL CHECK (status IN ('pending','active','reserved','sold','archived','rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rakmarket_listings_status_date_idx ON rakmarket_listings(status, created_at DESC);
CREATE INDEX IF NOT EXISTS rakmarket_listings_seller_idx ON rakmarket_listings(seller_id);
CREATE TABLE IF NOT EXISTS rakmarket_orders (
    id BIGSERIAL PRIMARY KEY,
    listing_id BIGINT NOT NULL REFERENCES rakmarket_listings(id),
    buyer_id BIGINT NOT NULL REFERENCES rakmarket_users(id),
    seller_id BIGINT NOT NULL REFERENCES rakmarket_users(id),
    amount BIGINT NOT NULL CHECK (amount > 0),
    status TEXT NOT NULL CHECK (status IN ('reserved','transferred','disputed','completed','refunded')),
    dispute TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (buyer_id <> seller_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS rakmarket_orders_listing_active_idx ON rakmarket_orders(listing_id) WHERE status <> 'refunded';
CREATE INDEX IF NOT EXISTS rakmarket_orders_buyer_idx ON rakmarket_orders(buyer_id);
CREATE INDEX IF NOT EXISTS rakmarket_orders_seller_idx ON rakmarket_orders(seller_id);
CREATE TABLE IF NOT EXISTS rakmarket_deposits (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES rakmarket_users(id),
    amount BIGINT NOT NULL CHECK (amount > 0),
    invoice_id BIGINT UNIQUE,
    invoice_url TEXT,
    status TEXT NOT NULL CHECK (status IN ('creating','active','paid','expired','failed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    paid_at TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS rakmarket_deposits_active_idx ON rakmarket_deposits(status, created_at);
CREATE TABLE IF NOT EXISTS rakmarket_wallet_events (
    id BIGSERIAL PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES rakmarket_users(id),
    delta BIGINT NOT NULL CHECK (delta <> 0),
    kind TEXT NOT NULL,
    reference TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(kind, reference, user_id)
);

-- Additive migration: existing users, balances and completed deals are retained.
ALTER TABLE rakmarket_users ADD COLUMN IF NOT EXISTS bio TEXT NOT NULL DEFAULT ''
    CHECK (char_length(bio) <= 300);
CREATE TABLE IF NOT EXISTS rakmarket_reviews (
    order_id BIGINT PRIMARY KEY REFERENCES rakmarket_orders(id),
    rating SMALLINT NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '' CHECK (char_length(comment) <= 500),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS rakmarket_reviews_date_idx ON rakmarket_reviews(created_at DESC);
