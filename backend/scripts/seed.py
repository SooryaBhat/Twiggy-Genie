"""
Idempotent dataset seeder for Twiggy Genie.
Loads the official dataset (120 restaurants, 3,000 dishes) from twiggy_genie_v1/
into Supabase PostgreSQL while preserving exact IDs (R001..R120, D0001..D3000).

Usage:
    python backend/scripts/seed.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

ROOT_DIR = Path(__file__).resolve().parents[2]
DATASET_DIR = ROOT_DIR / "twiggy_genie_v1"

RESTAURANT_FIELDS = [
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
]

DISH_FIELDS = [
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
]


def load_json(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def normalize_allergen(raw: str) -> str:
    s = raw.strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "peanuts": "peanut",
        "tree_nuts": "tree_nut",
        "treenut": "tree_nut",
        "treenuts": "tree_nut",
        "eggs": "egg",
        "shellfishes": "shellfish",
        "prawns": "shellfish",
        "milk": "dairy",
        "lactose": "dairy",
        "wheat": "gluten",
        "soya": "soy",
        "soybeans": "soy",
    }
    return aliases.get(s, s)


def chunked(items: list[dict], size: int):
    for i in range(0, len(items), size):
        yield items[i : i + size]


def main() -> int:
    load_dotenv(ROOT_DIR / ".env")
    supabase_url = os.getenv("SUPABASE_URL")
    supabase_key = os.getenv("SUPABASE_SECRET_KEY") or os.getenv("SUPABASE_SERVICE_ROLE_KEY")

    if not supabase_url or not supabase_key:
        print("ERROR: Missing SUPABASE_URL or SUPABASE_SECRET_KEY in .env", file=sys.stderr)
        return 1

    restaurants_raw = load_json(DATASET_DIR / "restaurants.json")
    dishes_raw = load_json(DATASET_DIR / "dishes.json")

    restaurants = [{k: r[k] for k in RESTAURANT_FIELDS} for r in restaurants_raw]
    dishes = []
    for d in dishes_raw:
        row = {k: d[k] for k in DISH_FIELDS}
        row["allergens"] = sorted({normalize_allergen(a) for a in (row["allergens"] or []) if a.strip()})
        dishes.append(row)

    print(f"Loaded dataset: {len(restaurants)} restaurants, {len(dishes)} dishes")

    client = create_client(supabase_url, supabase_key)

    # Quick schema check before seeding
    try:
        client.table("restaurants").select("id").limit(1).execute()
        client.table("dishes").select("id").limit(1).execute()
    except Exception as exc:
        print(
            "ERROR: Supabase tables 'restaurants' / 'dishes' are not ready yet.\n"
            "Run supabase/schema.sql in Supabase Dashboard -> SQL Editor first.\n"
            f"Details: {exc}",
            file=sys.stderr,
        )
        return 2

    # Upsert restaurants in batches
    for batch in chunked(restaurants, 50):
        client.table("restaurants").upsert(batch, on_conflict="id").execute()
    print(f"Upserted {len(restaurants)} restaurants.")

    # Upsert dishes in batches
    for idx, batch in enumerate(chunked(dishes, 250), start=1):
        client.table("dishes").upsert(batch, on_conflict="id").execute()
        print(f"  Batch {idx}: upserted {len(batch)} dishes")

    # Verify final row counts
    r_count = client.table("restaurants").select("id", count="exact").execute().count
    d_count = client.table("dishes").select("id", count="exact").execute().count
    print(f"Verification complete: restaurants={r_count}, dishes={d_count}")

    if r_count != len(restaurants) or d_count != len(dishes):
        print("WARNING: Row counts do not match dataset counts!", file=sys.stderr)
        return 3

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
