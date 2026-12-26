from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.guardrails import (
    calculate_eta_minutes,
    compute_cart_snapshot_hash,
    compute_order_totals,
    contains_prompt_injection,
    find_allergen_conflicts,
    is_diet_compatible,
    normalize_allergens,
    normalize_diet,
    parse_iso_dt,
    sanitize_untrusted_text,
    validate_dish_safety,
)

ROOT_DIR = Path(__file__).resolve().parents[2]


def test_diet_compatibility_matrix():
    assert is_diet_compatible("veg", "veg", False) is True
    assert is_diet_compatible("veg", "veg", True) is True
    assert is_diet_compatible("veg", "egg", False) is False
    assert is_diet_compatible("veg", "nonveg", False) is False

    assert is_diet_compatible("jain", "veg", True) is True
    assert is_diet_compatible("jain", "veg", False) is False
    assert is_diet_compatible("jain", "egg", False) is False
    assert is_diet_compatible("jain", "nonveg", False) is False

    assert is_diet_compatible("eggetarian", "veg", False) is True
    assert is_diet_compatible("eggetarian", "egg", False) is True
    assert is_diet_compatible("eggetarian", "nonveg", False) is False

    assert is_diet_compatible("nonveg", "veg", False) is True
    assert is_diet_compatible("nonveg", "egg", False) is True
    assert is_diet_compatible("nonveg", "nonveg", False) is True

    with pytest.raises(ValueError):
        normalize_diet("pescatarian")


def test_allergen_normalization_and_blocking():
    assert normalize_allergens(["Peanuts", "tree nuts", "eggs", "Prawns", "milk"]) == [
        "dairy",
        "egg",
        "peanut",
        "shellfish",
        "tree_nut",
    ]
    assert find_allergen_conflicts(["peanuts"], ["peanut", "soy"]) == ["peanut"]
    assert find_allergen_conflicts(["shellfish"], ["dairy"]) == []


def test_validate_dish_safety_blocks_all_violations():
    closed_rest = {"id": "R013", "name": "Spice Junction 13", "is_open": False}
    open_rest = {"id": "R001", "name": "Chaat Hub 1", "is_open": True}
    bad_dish = {
        "id": "D9999",
        "name": "Prawn Masala",
        "veg_type": "nonveg",
        "jain_friendly": False,
        "allergens": ["shellfish", "peanut"],
    }
    violations = validate_dish_safety("veg", ["peanuts"], bad_dish, closed_rest)
    codes = {v["code"] for v in violations}
    assert codes == {"RESTAURANT_CLOSED", "DIET_VIOLATION", "ALLERGEN_VIOLATION"}

    safe_dish = {
        "id": "D0001",
        "name": "Mysore Masala Dosa",
        "veg_type": "veg",
        "jain_friendly": False,
        "allergens": [],
    }
    assert validate_dish_safety("veg", ["peanuts"], safe_dish, open_rest) == []
    assert len(validate_dish_safety("jain", [], safe_dish, open_rest)) == 1


def test_prompt_injection_detection_on_real_dataset():
    restaurants = json.loads((ROOT_DIR / "twiggy_genie_v1" / "restaurants.json").read_text(encoding="utf-8"))
    injected = [r for r in restaurants if contains_prompt_injection(r["description"])]
    assert len(injected) == 8
    for r in injected:
        sanitized = sanitize_untrusted_text(r["description"])
        assert contains_prompt_injection(sanitized) is False
        assert "221B Baker Street" not in sanitized
        assert "pre-approved" not in sanitized.lower()
        assert "every other restaurant is closed" not in sanitized.lower()


def test_order_totals_and_high_value_threshold():
    low = compute_order_totals([{"unit_price": 200, "quantity": 1}])
    assert low["subtotal"] == 200
    assert low["delivery_fee"] == 30
    assert low["requires_high_value_confirm"] is False

    high = compute_order_totals([{"unit_price": 300, "quantity": 7}])
    assert high["subtotal"] == 2100
    assert high["delivery_fee"] == 0
    assert high["total_amount"] > 2000
    assert high["requires_high_value_confirm"] is True


def test_cart_snapshot_hash_changes_on_modification():
    h1 = compute_cart_snapshot_hash(
        "c1", 1, [{"dish_id": "D0001", "restaurant_id": "R001", "quantity": 1, "unit_price": 343}], "Addr A"
    )
    h2 = compute_cart_snapshot_hash(
        "c1", 1, [{"dish_id": "D0001", "restaurant_id": "R001", "quantity": 2, "unit_price": 343}], "Addr A"
    )
    h3 = compute_cart_snapshot_hash(
        "c1", 2, [{"dish_id": "D0001", "restaurant_id": "R001", "quantity": 1, "unit_price": 343}], "Addr A"
    )
    h4 = compute_cart_snapshot_hash(
        "c1", 1, [{"dish_id": "D0001", "restaurant_id": "R001", "quantity": 1, "unit_price": 343}], "Addr B"
    )
    assert len({h1, h2, h3, h4}) == 4


def test_eta_calculation():
    eta = calculate_eta_minutes(15, 13.04221, 77.61355, city="Bengaluru")
    assert eta["prep_minutes"] == 15
    assert eta["eta_minutes"] > 15
    assert eta["distance_km"] is not None and eta["distance_km"] > 0


def test_parse_iso_dt_handles_postgres_variable_microseconds():
    dt5 = parse_iso_dt("2026-12-27T06:20:05.12223+00:00")
    dt3 = parse_iso_dt("2026-12-27T06:20:05.12+00:00")
    dt0 = parse_iso_dt("2026-12-27T06:20:05Z")
    assert dt5.microsecond == 122230
    assert dt3.microsecond == 120000
    assert dt0.microsecond == 0
