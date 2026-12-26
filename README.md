# Twiggy Genie — AI-Powered Food Ordering Platform & MCP Server

India AI Open Round 2 submission: a safety-first food delivery backend (**Twiggy**), an official **Model Context Protocol (MCP)** Streamable HTTP server (`/mcp`), and a streaming Gemini AI web assistant (**Genie**), backed by the real 120-restaurant / 3,000-dish dataset in Supabase PostgreSQL.

## Key Features

- **Real Dataset (IDs preserved verbatim):** 120 restaurants (`R001`–`R120`), 3,000 dishes (`D0001`–`D3000`) across 6 cities (Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai).
- **Hard Backend Safety Guardrails** (never prompt-only):
  - Dietary enforcement: `veg`, `jain`, `eggetarian`, `nonveg`.
  - Allergen blocking (with alias normalization e.g. `peanuts` → `peanut`) on search, menu, `add_to_cart`, `preview_order`, and `place_order`.
  - Closed-restaurant blocking (9 restaurants with `is_open: false`).
  - Prompt-injection sanitization for untrusted restaurant descriptions (8 injected descriptions in dataset).
  - Single-use, 5-minute expiring `confirmation_id` bound to `(user_id, cart_id, cart_version, cart_snapshot_hash)` stored in Supabase.
  - Extra second confirmation enforced for orders exceeding **₹2,000**.
- **Official MCP Server (`/mcp`):**
  - Built with official `mcp` Python SDK (`MCPServer`, Streamable HTTP).
  - Bearer token authentication (`Authorization: Bearer <token>`), strict per-user isolation.
  - Exposes all 8 typed tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
- **Evaluation Token API:** Exact contract `POST /api/eval/token` accepting `{ diet, allergens, city, budget }` and returning `{ "token": "..." }`.
- **Genie Web Assistant:** React + TypeScript + Vite + Tailwind CSS with SSE streaming, expandable MCP tool-call cards, live cart panel, order preview & explicit confirmation, and order tracking.

## Quick Start (Local Development)

### 1. Environment Variables
Copy `.env.example` to `.env` and fill in your credentials (never commit `.env`):
```bash
cp .env.example .env
```

### 2. Supabase Database Setup
1. Open your Supabase Dashboard → **SQL Editor** → **New query**.
2. Paste the contents of [`supabase/schema.sql`](supabase/schema.sql) and click **Run**.
3. Seed the real dataset:
```bash
python backend/scripts/seed.py
```

### 3. Run Backend & MCP Server
```bash
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload --port 8000
```
- REST API: `http://localhost:8000/api/*` (Swagger docs: `http://localhost:8000/docs`)
- MCP Endpoint: `http://localhost:8000/mcp` (Streamable HTTP)

### 4. Run Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

## Connecting an MCP Client / MCP Inspector

1. Obtain a Bearer token:
```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Bengaluru","budget":500}'
```
2. Launch MCP Inspector:
```bash
npx @modelcontextprotocol/inspector
```
3. Choose **Streamable HTTP**, URL `http://localhost:8000/mcp`, and add header:
   `Authorization: Bearer <your-token>`
4. Click **Connect** → you will see all 8 tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).

## Testing & Evaluation

```bash
# Unit tests (diet, allergens, prompt-injection sanitization, totals, snapshot hash, ETA)
$env:PYTHONPATH="backend"
python -m pytest backend/tests/test_guardrails.py -v

# Live end-to-end REST + MCP client integration tests
python -m pytest backend/tests/test_mcp_and_api_live.py -v

# Automated Genie evaluation (25+ intents from intents.json)
python eval/run_eval.py --count 25
```

## Deployment

- **Backend + MCP (`render.yaml`):** Connect this GitHub repo to Render → Blueprint → set `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `GEMINI_API_KEY`, `CORS_ORIGINS`, `PUBLIC_BASE_URL`.
- **Frontend (`frontend/vercel.json`):** Import this repo in Vercel with **Root Directory** `frontend` and set `VITE_API_BASE_URL` to your Render backend URL.

See [`ARCHITECTURE.md`](ARCHITECTURE.md) for system design and security details.
