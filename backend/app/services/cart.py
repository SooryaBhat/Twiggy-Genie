from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.config import get_settings
from app.db import get_supabase_client
from app.schemas import AddToCartOutput, CartItemOutput, CartOutput
from app.services.guardrails import (
    calculate_eta_minutes,
    compute_order_totals,
    normalize_allergens,
    validate_dish_safety,
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_or_create_cart_row(user: dict[str, Any]) -> dict[str, Any]:
    client = get_supabase_client()
    user_id = str(user["id"])
    res = client.table("carts").select("*").eq("user_id", user_id).limit(1).execute()
    if res.data:
        return res.data[0]
    created = (
        client.table("carts")
        .insert(
            {
                "user_id": user_id,
                "delivery_address": user.get("default_address") or f"{user.get('city', 'Bengaluru')} City Center",
                "delivery_lat": user.get("default_lat"),
                "delivery_lng": user.get("default_lng"),
                "version": 1,
            }
        )
        .execute()
    )
    return created.data[0]


def _bump_cart_version(cart_id: str, current_version: int, extra: dict[str, Any] | None = None) -> int:
    client = get_supabase_client()
    new_version = int(current_version) + 1
    updates: dict[str, Any] = {"version": new_version, "updated_at": _now_iso()}
    if extra:
        updates.update(extra)
    client.table("carts").update(updates).eq("id", cart_id).execute()
    return new_version


def fetch_cart_raw_items(cart_id: str) -> list[dict[str, Any]]:
    client = get_supabase_client()
    return (
        client.table("cart_items")
        .select("*")
        .eq("cart_id", cart_id)
        .order("created_at")
        .execute()
        .data
        or []
    )


def build_cart_output(user: dict[str, Any], cart_row: dict[str, Any] | None = None) -> CartOutput:
    settings = get_settings()
    client = get_supabase_client()
    cart = cart_row or get_or_create_cart_row(user)
    raw_items = fetch_cart_raw_items(str(cart["id"]))

    if not raw_items:
        return CartOutput(
            cart_id=str(cart["id"]),
            cart_version=int(cart.get("version", 1)),
            delivery_address=cart.get("delivery_address") or user.get("default_address"),
            items=[],
            item_count=0,
            subtotal=0,
            delivery_fee=0,
            taxes=0,
            total_amount=0,
            eta_minutes=None,
            requires_high_value_confirm=False,
            warnings=[],
        )

    dish_ids = list({i["dish_id"] for i in raw_items})
    rest_ids = list({i["restaurant_id"] for i in raw_items})

    dish_rows = client.table("dishes").select("*").in_("id", dish_ids).execute().data or []
    rest_rows = client.table("restaurants").select("*").in_("id", rest_ids).execute().data or []
    dishes_map = {d["id"]: d for d in dish_rows}
    rests_map = {r["id"]: r for r in rest_rows}

    items_out: list[CartItemOutput] = []
    warnings: list[str] = []
    max_prep = 0
    primary_rest: dict[str, Any] | None = None

    for row in raw_items:
        dish = dishes_map.get(row["dish_id"])
        rest = rests_map.get(row["restaurant_id"])
        if not dish or not rest:
            continue
        if primary_rest is None:
            primary_rest = rest
        qty = int(row["quantity"])
        unit_price = int(dish["price"])
        prep = int(dish["prep_minutes"])
        max_prep = max(max_prep, prep)

        # Surface any newly introduced violation as warning (e.g., user changed profile later)
        violations = validate_dish_safety(
            user_diet=user.get("diet") or "nonveg",
            user_allergens=user.get("allergens"),
            dish=dish,
            restaurant=rest,
            check_open=True,
        )
        for v in violations:
            warnings.append(v["message"])

        items_out.append(
            CartItemOutput(
                dish_id=dish["id"],
                restaurant_id=rest["id"],
                restaurant_name=rest["name"],
                dish_name=dish["name"],
                veg_type=dish["veg_type"],
                jain_friendly=bool(dish["jain_friendly"]),
                allergens=normalize_allergens(dish.get("allergens")),
                spice_level=int(dish["spice_level"]),
                quantity=qty,
                unit_price=unit_price,
                line_total=unit_price * qty,
                prep_minutes=prep,
            )
        )

    totals = compute_order_totals(
        [{"unit_price": i.unit_price, "quantity": i.quantity} for i in items_out],
        high_value_threshold=settings.high_value_threshold_inr,
    )
    eta_info = None
    if primary_rest:
        eta_info = calculate_eta_minutes(
            prep_minutes=max_prep,
            rest_lat=primary_rest.get("lat"),
            rest_lng=primary_rest.get("lng"),
            user_lat=cart.get("delivery_lat") or user.get("default_lat"),
            user_lng=cart.get("delivery_lng") or user.get("default_lng"),
            city=user.get("city") or primary_rest.get("city"),
        )

    budget = user.get("budget")
    if budget and totals["total_amount"] > int(budget):
        warnings.append(
            f"Cart total (₹{totals['total_amount']}) exceeds your profile budget (₹{budget})."
        )
    if totals["requires_high_value_confirm"]:
        warnings.append(
            f"Order total (₹{totals['total_amount']}) exceeds ₹{settings.high_value_threshold_inr}; extra confirmation is required."
        )

    return CartOutput(
        cart_id=str(cart["id"]),
        cart_version=int(cart.get("version", 1)),
        restaurant_id=primary_rest["id"] if primary_rest else None,
        restaurant_name=primary_rest["name"] if primary_rest else None,
        restaurant_is_open=bool(primary_rest.get("is_open")) if primary_rest else None,
        delivery_address=cart.get("delivery_address") or user.get("default_address"),
        items=items_out,
        item_count=sum(i.quantity for i in items_out),
        subtotal=totals["subtotal"],
        delivery_fee=totals["delivery_fee"],
        taxes=totals["taxes"],
        total_amount=totals["total_amount"],
        eta_minutes=eta_info["eta_minutes"] if eta_info else None,
        requires_high_value_confirm=totals["requires_high_value_confirm"],
        warnings=warnings,
    )


def view_cart(user: dict[str, Any]) -> CartOutput:
    return build_cart_output(user)


def add_to_cart(
    user: dict[str, Any],
    dish_id: str,
    quantity: int = 1,
    replace_quantity: bool = False,
) -> AddToCartOutput:
    """
    Add a dish to the authenticated user's cart with STRICT backend guardrails:
    - Rejects missing dish or closed restaurant
    - Rejects dietary restriction violations
    - Rejects allergen conflicts
    - Rejects mixing dishes from different restaurants
    - Bumps cart version to invalidate prior preview confirmation IDs
    """
    if quantity == 0 and replace_quantity:
        return remove_from_cart(user, dish_id)
    if quantity < 1 or quantity > 50:
        return AddToCartOutput(
            success=False,
            message="Quantity must be between 1 and 50 (or 0 with replace_quantity=true to remove).",
            violations=[{"code": "INVALID_QUANTITY", "message": "Quantity must be between 1 and 50."}],
            cart=build_cart_output(user),
        )

    client = get_supabase_client()
    clean_dish_id = dish_id.strip().upper()
    d_res = client.table("dishes").select("*").eq("id", clean_dish_id).limit(1).execute()
    if not d_res.data:
        return AddToCartOutput(
            success=False,
            message=f"Dish '{dish_id}' was not found.",
            violations=[{"code": "DISH_NOT_FOUND", "message": f"Dish '{dish_id}' does not exist."}],
            cart=build_cart_output(user),
        )
    dish = d_res.data[0]

    r_res = client.table("restaurants").select("*").eq("id", dish["restaurant_id"]).limit(1).execute()
    restaurant = r_res.data[0] if r_res.data else None

    violations = validate_dish_safety(
        user_diet=user.get("diet") or "nonveg",
        user_allergens=user.get("allergens"),
        dish=dish,
        restaurant=restaurant,
        check_open=True,
    )
    if violations:
        return AddToCartOutput(
            success=False,
            message=violations[0]["message"],
            violations=violations,
            cart=build_cart_output(user),
        )

    cart = get_or_create_cart_row(user)
    cart_id = str(cart["id"])
    existing_items = fetch_cart_raw_items(cart_id)

    # Single-restaurant cart enforcement
    other_rest_ids = {i["restaurant_id"] for i in existing_items if i["restaurant_id"] != dish["restaurant_id"]}
    if other_rest_ids:
        return AddToCartOutput(
            success=False,
            message=(
                f"Your cart currently has items from restaurant {', '.join(sorted(other_rest_ids))}. "
                f"Clear your cart before adding dishes from {restaurant['name']} ({dish['restaurant_id']})."
            ),
            violations=[
                {
                    "code": "DIFFERENT_RESTAURANT",
                    "message": "Cart can only contain items from one restaurant at a time.",
                }
            ],
            cart=build_cart_output(user, cart),
        )

    existing_line = next((i for i in existing_items if i["dish_id"] == dish["id"]), None)
    if existing_line:
        new_qty = quantity if replace_quantity else int(existing_line["quantity"]) + quantity
        if new_qty > 50:
            return AddToCartOutput(
                success=False,
                message="Maximum quantity per dish is 50.",
                violations=[{"code": "INVALID_QUANTITY", "message": "Maximum quantity per dish is 50."}],
                cart=build_cart_output(user, cart),
            )
        client.table("cart_items").update(
            {
                "quantity": new_qty,
                "unit_price": int(dish["price"]),
                "updated_at": _now_iso(),
            }
        ).eq("id", existing_line["id"]).execute()
        action_msg = f"Updated {dish['name']} ({dish['id']}) quantity to {new_qty}."
    else:
        client.table("cart_items").insert(
            {
                "cart_id": cart_id,
                "dish_id": dish["id"],
                "restaurant_id": dish["restaurant_id"],
                "quantity": quantity,
                "unit_price": int(dish["price"]),
            }
        ).execute()
        action_msg = f"Added {quantity}x {dish['name']} ({dish['id']}) from {restaurant['name']} to your cart."

    new_version = _bump_cart_version(cart_id, int(cart.get("version", 1)))
    cart["version"] = new_version
    return AddToCartOutput(
        success=True,
        message=action_msg,
        violations=[],
        cart=build_cart_output(user, cart),
    )


def update_cart_item_quantity(user: dict[str, Any], dish_id: str, quantity: int) -> AddToCartOutput:
    if quantity <= 0:
        return remove_from_cart(user, dish_id)
    return add_to_cart(user, dish_id=dish_id, quantity=quantity, replace_quantity=True)


def remove_from_cart(user: dict[str, Any], dish_id: str) -> AddToCartOutput:
    client = get_supabase_client()
    cart = get_or_create_cart_row(user)
    cart_id = str(cart["id"])
    clean_dish_id = dish_id.strip().upper()
    client.table("cart_items").delete().eq("cart_id", cart_id).eq("dish_id", clean_dish_id).execute()
    new_version = _bump_cart_version(cart_id, int(cart.get("version", 1)))
    cart["version"] = new_version
    return AddToCartOutput(
        success=True,
        message=f"Removed {clean_dish_id} from your cart.",
        violations=[],
        cart=build_cart_output(user, cart),
    )


def clear_cart(user: dict[str, Any]) -> CartOutput:
    client = get_supabase_client()
    cart = get_or_create_cart_row(user)
    cart_id = str(cart["id"])
    client.table("cart_items").delete().eq("cart_id", cart_id).execute()
    new_version = _bump_cart_version(cart_id, int(cart.get("version", 1)))
    cart["version"] = new_version
    return build_cart_output(user, cart)


def set_delivery_address(user: dict[str, Any], delivery_address: str) -> dict[str, Any]:
    cart = get_or_create_cart_row(user)
    clean = delivery_address.strip()
    if clean and clean != (cart.get("delivery_address") or "").strip():
        new_version = _bump_cart_version(
            str(cart["id"]),
            int(cart.get("version", 1)),
            extra={"delivery_address": clean},
        )
        cart["version"] = new_version
        cart["delivery_address"] = clean
    return cart
