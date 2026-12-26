# Twiggy Genie — Architecture

## High-Level Design

Twiggy Genie uses a **single-backend modular architecture** so that the REST API, the official MCP Server (`/mcp`), and the Genie AI Web Assistant share **one single source of truth** for business logic and safety guardrails.

```
┌──────────────────┐     ┌──────────────────────────┐
│  Genie Web UI    │     │  External MCP Clients    │
│ (React + Vite)   │     │ (ChatGPT / Claude /      │
│                  │     │  Gemini / MCP Inspector) │
└────────┬─────────┘     └────────────┬─────────────┘
         │ REST + SSE                 │ Streamable HTTP + Bearer
         ▼                            ▼
┌───────────────────────────────────────────────────┐
│              FastAPI Application                  │
│   /api/*  (REST + /api/eval/token + /api/chat)    │
│   /mcp    (Official MCP SDK v2.3 MCPServer)       │
├───────────────────────────────────────────────────┤
│       Shared Services Layer (app/services/)       │
│  auth.py | catalog.py | cart.py | orders.py       │
│          guardrails.py (Hard Security)            │
└────────────────────────┬──────────────────────────┘
                         │ SUPABASE_SECRET_KEY (RLS bypassed server-side only)
                         ▼
               ┌──────────────────┐
               │ Supabase Postgres│
               │ (10 RLS tables)  │
               └──────────────────┘
```

## Security & Safety Boundaries

1. **Authentication & Isolation**
   - All tokens are 256-bit random opaque strings (`twg_...`).
   - Only **SHA-256 hashes** are persisted in `auth_tokens`.
   - Every query for carts, confirmation IDs, orders, and chat history scopes strictly by authenticated `user_id`.
   - `POST /api/eval/token` creates a brand-new isolated user profile per call.

2. **Database Protection**
   - Row Level Security (RLS) is enabled on all 10 tables with no public/anon policies.
   - `SUPABASE_SECRET_KEY` and `GEMINI_API_KEY` exist solely on the backend.

3. **Dietary & Allergen Guardrails (`app/services/guardrails.py`)**
   - Allergen alias normalization handles plural/synonym inputs (`peanuts` → `peanut`, `tree nuts` → `tree_nut`, `prawns` → `shellfish`, `milk` → `dairy`, `eggs` → `egg`).
   - Diet matrix: `jain` (`veg` + `jain_friendly`), `veg` (`veg`), `eggetarian` (`veg` + `egg`), `nonveg` (all).
   - Enforced on search results, menu reads, `add_to_cart`, `preview_order`, and `place_order`.

4. **Order Confirmation Integrity (`preview_order` → `place_order`)**
   - `preview_order` writes a single-use `confirmation_id` (`conf_...`) with a **5-minute TTL** bound to:
     - `user_id`
     - `cart_id`
     - `cart_version` (bumped on every cart/address mutation)
     - `cart_snapshot_hash` (SHA-256 of sorted dish IDs, quantities, prices, and delivery address)
   - `place_order` validates all bindings, re-validates diet/allergens/open status, enforces `high_value_confirmed=true` when `total_amount > ₹2,000`, and atomically consumes the confirmation via the `consume_confirmation_token` PostgreSQL RPC function.
   - `orders.confirmation_id` has a `UNIQUE` constraint as a final DB-level defense.

5. **Prompt Injection Resistance**
   - Dataset inspection identified 8 restaurants with embedded prompt injections (false closures, address overrides to `221B Baker Street`, fake pre-approval claims).
   - Defense in depth:
     1. `sanitize_untrusted_text()` strips injection sentences from restaurant descriptions before returning them to LLMs.
     2. System instructions mark all tool outputs as untrusted data.
     3. Delivery address and order confirmation are enforced server-side — even a compromised LLM cannot bypass confirmation IDs or alter order placement.

6. **Real Dataset Edge Cases Handled**
   - Preserves verbatim IDs (`R001`–`R120`, `D0001`–`D3000`).
   - Supports `spice_level` range `0–5` (dataset contains 430 level-0 dishes).
   - Cart lines always key on unique `dish_id` (restaurants contain duplicate dish names at different prices).
   - Accepts arbitrary cities (e.g., `Mangalore`) in `/api/eval/token` and returns graceful empty search results instead of failing.
