-- Twiggy Genie - Supabase PostgreSQL Schema
-- India AI Open Round 2
-- Run this entire script ONCE in Supabase Dashboard -> SQL Editor -> New Query -> Run.
-- Safe & idempotent: uses CREATE TABLE IF NOT EXISTS / CREATE INDEX IF NOT EXISTS.

-- Enable UUID generation helper
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Restaurants (dataset IDs R001..R120 preserved verbatim)
CREATE TABLE IF NOT EXISTS public.restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    rating NUMERIC(3,1) NOT NULL CHECK (rating >= 0 AND rating <= 5),
    open_hours TEXT NOT NULL,
    is_open BOOLEAN NOT NULL DEFAULT TRUE,
    price_band SMALLINT NOT NULL CHECK (price_band >= 1 AND price_band <= 4),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Dishes (dataset IDs D0001..D3000 preserved verbatim)
-- NOTE: Actual dataset spice_level ranges from 0 to 5.
CREATE TABLE IF NOT EXISTS public.dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES public.restaurants(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    veg_type TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly BOOLEAN NOT NULL DEFAULT FALSE,
    spice_level SMALLINT NOT NULL CHECK (spice_level >= 0 AND spice_level <= 5),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    price INTEGER NOT NULL CHECK (price > 0),
    prep_minutes INTEGER NOT NULL CHECK (prep_minutes > 0),
    rating NUMERIC(3,1) NOT NULL CHECK (rating >= 0 AND rating <= 5),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 3. Users & dietary/allergen profiles
-- Supports email/password signup, Demo Sessions, and POST /api/eval/token users.
CREATE TABLE IF NOT EXISTS public.users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE,
    password_hash TEXT,
    display_name TEXT NOT NULL DEFAULT 'Twiggy User',
    diet TEXT NOT NULL DEFAULT 'nonveg' CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    city TEXT NOT NULL DEFAULT 'Bengaluru',
    budget INTEGER CHECK (budget IS NULL OR budget > 0),
    default_lat DOUBLE PRECISION,
    default_lng DOUBLE PRECISION,
    default_address TEXT,
    account_type TEXT NOT NULL DEFAULT 'user' CHECK (account_type IN ('user', 'demo', 'eval')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 4. Bearer Auth Tokens (ONLY SHA-256 hashes stored, never raw tokens)
CREATE TABLE IF NOT EXISTS public.auth_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    label TEXT NOT NULL DEFAULT 'session',
    expires_at TIMESTAMPTZ,
    revoked BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. User-isolated shopping carts (one active cart per user)
CREATE TABLE IF NOT EXISTS public.carts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL UNIQUE REFERENCES public.users(id) ON DELETE CASCADE,
    delivery_address TEXT,
    delivery_lat DOUBLE PRECISION,
    delivery_lng DOUBLE PRECISION,
    version INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Cart Items (keyed by dish_id because restaurants can share dish names)
CREATE TABLE IF NOT EXISTS public.cart_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cart_id UUID NOT NULL REFERENCES public.carts(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES public.dishes(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES public.restaurants(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity > 0 AND quantity <= 50),
    unit_price INTEGER NOT NULL CHECK (unit_price > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (cart_id, dish_id)
);

-- 7. Single-use, expiring, user+cart-bound confirmation IDs
CREATE TABLE IF NOT EXISTS public.confirmation_tokens (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    cart_id UUID NOT NULL REFERENCES public.carts(id) ON DELETE CASCADE,
    cart_version INTEGER NOT NULL,
    cart_snapshot_hash TEXT NOT NULL,
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    taxes INTEGER NOT NULL DEFAULT 0 CHECK (taxes >= 0),
    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
    eta_minutes INTEGER NOT NULL CHECK (eta_minutes > 0),
    requires_high_value_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    high_value_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    delivery_address TEXT,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Orders
CREATE TABLE IF NOT EXISTS public.orders (
    id TEXT PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    restaurant_id TEXT REFERENCES public.restaurants(id),
    confirmation_id TEXT UNIQUE,
    status TEXT NOT NULL CHECK (status IN ('confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')),
    subtotal INTEGER NOT NULL CHECK (subtotal >= 0),
    delivery_fee INTEGER NOT NULL DEFAULT 0 CHECK (delivery_fee >= 0),
    taxes INTEGER NOT NULL DEFAULT 0 CHECK (taxes >= 0),
    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
    eta_minutes INTEGER NOT NULL CHECK (eta_minutes > 0),
    delivery_address TEXT,
    delivery_lat DOUBLE PRECISION,
    delivery_lng DOUBLE PRECISION,
    placed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    cancelled_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. Order Line Items (price & name snapshot at order time)
CREATE TABLE IF NOT EXISTS public.order_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    order_id TEXT NOT NULL REFERENCES public.orders(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES public.dishes(id),
    restaurant_id TEXT NOT NULL REFERENCES public.restaurants(id),
    dish_name TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price INTEGER NOT NULL CHECK (unit_price > 0),
    line_total INTEGER NOT NULL CHECK (line_total > 0)
);

-- 10. Multi-turn Genie conversation history (isolated per user)
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.users(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content TEXT NOT NULL,
    tool_calls JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Indexes for fast filtering & lookups
CREATE INDEX IF NOT EXISTS idx_restaurants_city_open ON public.restaurants (city, is_open);
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON public.restaurants (cuisine);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant_id ON public.dishes (restaurant_id);
CREATE INDEX IF NOT EXISTS idx_dishes_veg_jain_price ON public.dishes (veg_type, jain_friendly, price);
CREATE INDEX IF NOT EXISTS idx_dishes_spice_level ON public.dishes (spice_level);
CREATE INDEX IF NOT EXISTS idx_dishes_allergens_gin ON public.dishes USING GIN (allergens);
CREATE INDEX IF NOT EXISTS idx_auth_tokens_user_id ON public.auth_tokens (user_id);
CREATE INDEX IF NOT EXISTS idx_cart_items_cart_id ON public.cart_items (cart_id);
CREATE INDEX IF NOT EXISTS idx_confirmation_tokens_user ON public.confirmation_tokens (user_id, expires_at);
CREATE INDEX IF NOT EXISTS idx_orders_user_placed ON public.orders (user_id, placed_at DESC);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON public.order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_user_session ON public.chat_messages (user_id, session_id, created_at);

-- Enable Row Level Security (RLS) on ALL tables.
-- No public/anon policies are defined: all access flows strictly through our
-- authenticated FastAPI backend using SUPABASE_SECRET_KEY (which bypasses RLS).
ALTER TABLE public.restaurants ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.dishes ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.auth_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.carts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.cart_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.confirmation_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.orders ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.order_items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;

-- Optional atomic RPC helper to prevent double-spend / race conditions on confirmation IDs
CREATE OR REPLACE FUNCTION public.consume_confirmation_token(
    p_confirmation_id TEXT,
    p_user_id UUID,
    p_cart_id UUID,
    p_cart_version INTEGER,
    p_cart_snapshot_hash TEXT
)
RETURNS SETOF public.confirmation_tokens
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
    RETURN QUERY
    UPDATE public.confirmation_tokens
    SET used_at = NOW()
    WHERE id = p_confirmation_id
      AND user_id = p_user_id
      AND cart_id = p_cart_id
      AND cart_version = p_cart_version
      AND cart_snapshot_hash = p_cart_snapshot_hash
      AND used_at IS NULL
      AND expires_at > NOW()
    RETURNING *;
END;
$$;
