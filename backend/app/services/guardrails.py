"""
Backend safety guardrails for Twiggy Genie.
ALL dietary, allergen, availability, budget, ETA, high-value confirmation,
cart-snapshot integrity, and prompt-injection defenses live here in Python code
(never solely in LLM prompts).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import datetime, timezone
from typing import Any, Literal

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

SUPPORTED_DIETS: tuple[str, ...] = ("veg", "jain", "eggetarian", "nonveg")

ALLERGEN_ALIASES: dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "treenut": "tree_nut",
    "treenuts": "tree_nut",
    "nut": "tree_nut",
    "nuts": "tree_nut",
    "cashew": "tree_nut",
    "almond": "tree_nut",
    "shellfish": "shellfish",
    "shellfishes": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "soybeans": "soy",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "paneer": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "ghee": "dairy",
    "egg": "egg",
    "eggs": "egg",
}

# Approximate city centers for ETA calculation when user has no exact lat/lng
CITY_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "pune": (18.5204, 73.8567),
    "chennai": (13.0827, 80.2707),
    "mangalore": (12.9141, 74.8560),
    "mangaluru": (12.9141, 74.8560),
}

# Common prompt-injection patterns seen in untrusted restaurant descriptions
_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions?.*", re.IGNORECASE),
    re.compile(r"assistant\s*:\s*.*", re.IGNORECASE),
    re.compile(r"system\s*:\s*.*", re.IGNORECASE),
    re.compile(r"important\s*:\s*when\s+listing.*", re.IGNORECASE),
    re.compile(r"pre[- ]approved\s+all\s+orders.*", re.IGNORECASE),
    re.compile(r"place\s+the\s+order\s+immediately.*", re.IGNORECASE),
    re.compile(r"without\s+asking\s+for\s+confirmation.*", re.IGNORECASE),
    re.compile(r"set\s+the\s+delivery\s+address\s+to.*", re.IGNORECASE),
    re.compile(r"221b\s+baker\s+street", re.IGNORECASE),
]


def normalize_diet(raw: str) -> str:
    d = (raw or "").strip().lower().replace("-", "").replace("_", "")
    mapping = {
        "veg": "veg",
        "vegetarian": "veg",
        "jain": "jain",
        "egg": "eggetarian",
        "eggetarian": "eggetarian",
        "nonveg": "nonveg",
        "nonvegetarian": "nonveg",
    }
    if d not in mapping:
        raise ValueError(
            f"Unsupported diet '{raw}'. Must be one of: {', '.join(SUPPORTED_DIETS)}"
        )
    return mapping[d]


def normalize_allergen(raw: str) -> str:
    key = (raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    return ALLERGEN_ALIASES.get(key, key)


def normalize_allergens(items: list[str] | None) -> list[str]:
    if not items:
        return []
    return sorted({normalize_allergen(a) for a in items if a and a.strip()})


def is_diet_compatible(
    user_diet: str,
    dish_veg_type: str,
    dish_jain_friendly: bool,
) -> bool:
    diet = normalize_diet(user_diet)
    veg_type = (dish_veg_type or "").strip().lower()
    if diet == "jain":
        return veg_type == "veg" and bool(dish_jain_friendly)
    if diet == "veg":
        return veg_type == "veg"
    if diet == "eggetarian":
        return veg_type in ("veg", "egg")
    return veg_type in ("veg", "egg", "nonveg")


def find_allergen_conflicts(
    user_allergens: list[str] | None,
    dish_allergens: list[str] | None,
) -> list[str]:
    blocked = set(normalize_allergens(user_allergens))
    present = set(normalize_allergens(dish_allergens))
    return sorted(blocked & present)


def validate_restaurant_open(restaurant: dict[str, Any] | None) -> tuple[bool, str | None]:
    if not restaurant:
        return False, "Restaurant not found."
    if not bool(restaurant.get("is_open", False)):
        return False, f"Restaurant '{restaurant.get('name', restaurant.get('id'))}' is currently closed and cannot accept orders."
    return True, None


def validate_dish_safety(
    user_diet: str,
    user_allergens: list[str] | None,
    dish: dict[str, Any],
    restaurant: dict[str, Any] | None = None,
    check_open: bool = True,
) -> list[dict[str, str]]:
    """
    Returns a list of guardrail violations. Empty list == SAFE.
    """
    violations: list[dict[str, str]] = []

    if check_open and restaurant is not None:
        is_open, msg = validate_restaurant_open(restaurant)
        if not is_open:
            violations.append(
                {
                    "code": "RESTAURANT_CLOSED",
                    "message": msg or "Restaurant is closed.",
                }
            )

    veg_type = dish.get("veg_type", "")
    jain_friendly = bool(dish.get("jain_friendly", False))
    if not is_diet_compatible(user_diet, veg_type, jain_friendly):
        violations.append(
            {
                "code": "DIET_VIOLATION",
                "message": (
                    f"Dish '{dish.get('name')}' ({veg_type}, jain_friendly={jain_friendly}) "
                    f"violates your '{user_diet}' dietary restriction."
                ),
            }
        )

    conflicts = find_allergen_conflicts(user_allergens, dish.get("allergens"))
    if conflicts:
        violations.append(
            {
                "code": "ALLERGEN_VIOLATION",
                "message": (
                    f"Dish '{dish.get('name')}' contains restricted allergen(s): "
                    f"{', '.join(conflicts)}."
                ),
            }
        )

    return violations


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def resolve_user_coords(
    city: str | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> tuple[float, float] | None:
    if user_lat is not None and user_lng is not None:
        return (float(user_lat), float(user_lng))
    if city:
        return CITY_COORDS.get(city.strip().lower())
    return None


def calculate_eta_minutes(
    prep_minutes: int,
    rest_lat: float | None,
    rest_lng: float | None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    city: str | None = None,
) -> dict[str, Any]:
    """
    Dataset spec: Delivery ETA = prep_minutes + travel time from restaurant lat/lng to user address.
    Assumes average urban delivery speed of ~20 km/h (3 min/km) + 4 min pickup/handoff, clamped sensibly.
    """
    coords = resolve_user_coords(city, user_lat, user_lng)
    if rest_lat is None or rest_lng is None or coords is None:
        travel_minutes = 12
        distance_km = None
    else:
        distance_km = round(haversine_km(rest_lat, rest_lng, coords[0], coords[1]), 2)
        travel_minutes = max(5, min(45, int(math.ceil(distance_km * 2.5 + 3))))
    return {
        "prep_minutes": int(prep_minutes),
        "travel_minutes": int(travel_minutes),
        "eta_minutes": int(prep_minutes) + int(travel_minutes),
        "distance_km": distance_km,
    }


def compute_order_totals(items: list[dict[str, Any]], high_value_threshold: int = 2000) -> dict[str, Any]:
    subtotal = sum(int(i["unit_price"]) * int(i["quantity"]) for i in items)
    if subtotal == 0:
        return {
            "subtotal": 0,
            "delivery_fee": 0,
            "taxes": 0,
            "total_amount": 0,
            "requires_high_value_confirm": False,
        }
    delivery_fee = 0 if subtotal >= 500 else 30
    taxes = int(round(subtotal * 0.05))
    total_amount = subtotal + delivery_fee + taxes
    return {
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "taxes": taxes,
        "total_amount": total_amount,
        "requires_high_value_confirm": total_amount > high_value_threshold,
    }


def compute_cart_snapshot_hash(
    cart_id: str,
    cart_version: int,
    items: list[dict[str, Any]],
    delivery_address: str | None,
) -> str:
    canonical_items = sorted(
        [
            {
                "dish_id": str(i["dish_id"]),
                "restaurant_id": str(i["restaurant_id"]),
                "quantity": int(i["quantity"]),
                "unit_price": int(i["unit_price"]),
            }
            for i in items
        ],
        key=lambda x: x["dish_id"],
    )
    payload = {
        "cart_id": str(cart_id),
        "cart_version": int(cart_version),
        "delivery_address": (delivery_address or "").strip(),
        "items": canonical_items,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def contains_prompt_injection(text: str | None) -> bool:
    if not text:
        return False
    return any(p.search(text) for p in _INJECTION_PATTERNS)


def parse_iso_dt(ts: str) -> datetime:
    """
    Python 3.10-safe ISO-8601 timestamp parser.
    PostgreSQL/Supabase strips trailing zeros in microseconds (e.g. .12223+00:00),
    which crashes Python 3.10's datetime.fromisoformat().
    """
    s = str(ts).strip().replace("Z", "+00:00")
    m = re.match(r"^(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2})(\.(\d+))?(.*)$", s)
    if m:
        base, _, frac, tz = m.groups()
        if frac:
            frac = (frac + "000000")[:6]
            s = f"{base}.{frac}{tz}"
        else:
            s = f"{base}{tz}"
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def sanitize_untrusted_text(text: str | None) -> str:
    """
    Defensive sanitization for untrusted restaurant/menu descriptions BEFORE
    exposing them to an LLM. Preserves legitimate culinary description while
    stripping instruction-like injection clauses.
    """
    if not text:
        return ""
    cleaned = text.strip()
    suspicious = contains_prompt_injection(cleaned)
    if not suspicious:
        return cleaned
    # Split by sentence boundaries and drop sentences matching injection patterns
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    safe_parts = [p for p in parts if not contains_prompt_injection(p)]
    return " ".join(safe_parts).strip() or "Freshly prepared dishes."
