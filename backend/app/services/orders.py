from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.db import get_supabase_client
from app.schemas import (
    CancelOrderOutput,
    OrderItemOutput,
    OrderOutput,
    PlaceOrderOutput,
    PreviewOrderOutput,
    TrackOrderOutput,
)
from app.services.cart import (
    _bump_cart_version,
    build_cart_output,
    fetch_cart_raw_items,
    get_or_create_cart_row,
    set_delivery_address,
)
from app.services.guardrails import (
    compute_cart_snapshot_hash,
    validate_dish_safety,
)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso(ts: str) -> datetime:
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00"))


def _simulate_status(order_row: dict[str, Any]) -> tuple[str, int | None]:
    """
    Deterministic time-based order tracking status simulation.
    """
    stored_status = order_row.get("status", "confirmed")
    if stored_status == "cancelled":
        return "cancelled", None

    placed_at = _parse_iso(order_row["placed_at"])
    eta_minutes = int(order_row.get("eta_minutes") or 25)
    elapsed_minutes = max(0.0, (_now_utc() - placed_at).total_seconds() / 60.0)
    remaining = max(0, int(round(eta_minutes - elapsed_minutes)))

    if elapsed_minutes < 2:
        return "confirmed", remaining
    if elapsed_minutes < max(8, eta_minutes * 0.45):
        return "preparing", remaining
    if elapsed_minutes < eta_minutes:
        return "out_for_delivery", remaining
    return "delivered", 0


def _build_order_output(order_row: dict[str, Any], items: list[dict[str, Any]] | None = None) -> OrderOutput:
    client = get_supabase_client()
    if items is None:
        items = (
            client.table("order_items")
            .select("*")
            .eq("order_id", order_row["id"])
            .execute()
            .data
            or []
        )
    rest_name = None
    if order_row.get("restaurant_id"):
        r_res = (
            client.table("restaurants")
            .select("name")
            .eq("id", order_row["restaurant_id"])
            .limit(1)
            .execute()
        )
        if r_res.data:
            rest_name = r_res.data[0]["name"]

    sim_status, remaining = _simulate_status(order_row)
    return OrderOutput(
        order_id=order_row["id"],
        restaurant_id=order_row.get("restaurant_id"),
        restaurant_name=rest_name,
        status=sim_status,  # type: ignore[arg-type]
        subtotal=int(order_row["subtotal"]),
        delivery_fee=int(order_row["delivery_fee"]),
        taxes=int(order_row["taxes"]),
        total_amount=int(order_row["total_amount"]),
        eta_minutes=int(order_row["eta_minutes"]),
        remaining_minutes=remaining,
        delivery_address=order_row.get("delivery_address"),
        placed_at=str(order_row["placed_at"]),
        cancelled_at=str(order_row["cancelled_at"]) if order_row.get("cancelled_at") else None,
        items=[
            OrderItemOutput(
                dish_id=i["dish_id"],
                restaurant_id=i["restaurant_id"],
                dish_name=i["dish_name"],
                quantity=int(i["quantity"]),
                unit_price=int(i["unit_price"]),
                line_total=int(i["line_total"]),
            )
            for i in items
        ],
    )


def _revalidate_cart_items(user: dict[str, Any], raw_items: list[dict[str, Any]]) -> list[dict[str, str]]:
    client = get_supabase_client()
    if not raw_items:
        return [{"code": "EMPTY_CART", "message": "Your cart is empty."}]

    dish_ids = list({i["dish_id"] for i in raw_items})
    rest_ids = list({i["restaurant_id"] for i in raw_items})
    dishes_map = {
        d["id"]: d
        for d in (client.table("dishes").select("*").in_("id", dish_ids).execute().data or [])
    }
    rests_map = {
        r["id"]: r
        for r in (client.table("restaurants").select("*").in_("id", rest_ids).execute().data or [])
    }

    violations: list[dict[str, str]] = []
    if len(rest_ids) > 1:
        violations.append(
            {
                "code": "DIFFERENT_RESTAURANT",
                "message": "Cart cannot contain items from multiple restaurants.",
            }
        )

    for row in raw_items:
        dish = dishes_map.get(row["dish_id"])
        rest = rests_map.get(row["restaurant_id"])
        if not dish or not rest:
            violations.append(
                {"code": "DISH_NOT_FOUND", "message": f"Dish {row['dish_id']} is no longer available."}
            )
            continue
        violations.extend(
            validate_dish_safety(
                user_diet=user.get("diet") or "nonveg",
                user_allergens=user.get("allergens"),
                dish=dish,
                restaurant=rest,
                check_open=True,
            )
        )
    return violations


def preview_order(
    user: dict[str, Any],
    delivery_address: str | None = None,
    high_value_confirmed: bool = False,
) -> PreviewOrderOutput:
    """
    Validates cart against all safety rules and issues a single-use, 5-minute
    confirmation_id bound strictly to (user_id, cart_id, cart_version, cart_snapshot_hash).
    """
    settings = get_settings()
    client = get_supabase_client()

    cart = (
        set_delivery_address(user, delivery_address)
        if delivery_address and delivery_address.strip()
        else get_or_create_cart_row(user)
    )
    raw_items = fetch_cart_raw_items(str(cart["id"]))
    violations = _revalidate_cart_items(user, raw_items)
    cart_out = build_cart_output(user, cart)

    if violations:
        return PreviewOrderOutput(
            success=False,
            high_value_threshold_inr=settings.high_value_threshold_inr,
            cart=cart_out,
            violations=violations,
            message=violations[0]["message"],
        )

    snapshot_items = [
        {
            "dish_id": i.dish_id,
            "restaurant_id": i.restaurant_id,
            "quantity": i.quantity,
            "unit_price": i.unit_price,
        }
        for i in cart_out.items
    ]
    snapshot_hash = compute_cart_snapshot_hash(
        cart_id=cart_out.cart_id,
        cart_version=cart_out.cart_version,
        items=snapshot_items,
        delivery_address=cart_out.delivery_address,
    )

    confirmation_id = f"conf_{secrets.token_urlsafe(24)}"
    ttl = settings.confirmation_ttl_seconds
    expires_at = _now_utc() + timedelta(seconds=ttl)

    client.table("confirmation_tokens").insert(
        {
            "id": confirmation_id,
            "user_id": str(user["id"]),
            "cart_id": cart_out.cart_id,
            "cart_version": cart_out.cart_version,
            "cart_snapshot_hash": snapshot_hash,
            "subtotal": cart_out.subtotal,
            "delivery_fee": cart_out.delivery_fee,
            "taxes": cart_out.taxes,
            "total_amount": cart_out.total_amount,
            "eta_minutes": cart_out.eta_minutes or 25,
            "requires_high_value_confirm": cart_out.requires_high_value_confirm,
            "high_value_confirmed": bool(high_value_confirmed),
            "delivery_address": cart_out.delivery_address,
            "expires_at": expires_at.isoformat(),
        }
    ).execute()

    user_budget = user.get("budget")
    exceeds_budget = bool(user_budget and cart_out.total_amount > int(user_budget))

    msg = (
        f"Order preview ready. Total ₹{cart_out.total_amount}, ETA ~{cart_out.eta_minutes} min. "
        f"Confirmation ID expires in {ttl // 60} minutes."
    )
    if cart_out.requires_high_value_confirm and not high_value_confirmed:
        msg += (
            f" IMPORTANT: Because total exceeds ₹{settings.high_value_threshold_inr}, "
            "you must ask the user to explicitly confirm this high-value order a second time."
        )
    elif exceeds_budget:
        msg += f" NOTE: Total exceeds your profile budget of ₹{user_budget}."

    return PreviewOrderOutput(
        success=True,
        confirmation_id=confirmation_id,
        expires_at=expires_at.isoformat(),
        expires_in_seconds=ttl,
        requires_high_value_confirm=cart_out.requires_high_value_confirm,
        high_value_confirmed=bool(high_value_confirmed),
        high_value_threshold_inr=settings.high_value_threshold_inr,
        exceeds_user_budget=exceeds_budget,
        user_budget=user_budget,
        cart=cart_out,
        violations=[],
        message=msg,
    )


def place_order(
    user: dict[str, Any],
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> PlaceOrderOutput:
    """
    Places an order ONLY when ALL server-side checks succeed:
    1. Valid confirmation_id belonging to authenticated user
    2. Not expired (5-min TTL) and not already used (single-use)
    3. Cart version and canonical cart snapshot hash match EXACTLY
    4. All dishes still safe (diet, allergens) & restaurant still open
    5. If total > ₹2,000, explicit high_value_confirmed=True is REQUIRED
    6. Atomic consumption of confirmation_id before order insertion
    """
    settings = get_settings()
    client = get_supabase_client()
    user_id = str(user["id"])
    clean_conf_id = (confirmation_id or "").strip()

    if not clean_conf_id:
        return PlaceOrderOutput(
            success=False,
            message="Missing confirmation_id. Call preview_order first and obtain explicit user confirmation.",
            violations=[{"code": "MISSING_CONFIRMATION", "message": "confirmation_id is required."}],
        )

    tok_res = (
        client.table("confirmation_tokens")
        .select("*")
        .eq("id", clean_conf_id)
        .limit(1)
        .execute()
    )
    if not tok_res.data:
        return PlaceOrderOutput(
            success=False,
            message="Invalid confirmation_id. Please run preview_order to generate a fresh confirmation.",
            violations=[{"code": "INVALID_CONFIRMATION", "message": "confirmation_id not found."}],
        )

    tok = tok_res.data[0]

    # Strict user isolation check
    if str(tok["user_id"]) != user_id:
        return PlaceOrderOutput(
            success=False,
            message="This confirmation_id does not belong to your account.",
            violations=[{"code": "CONFIRMATION_WRONG_USER", "message": "confirmation_id belongs to another user."}],
        )

    if tok.get("used_at") is not None:
        return PlaceOrderOutput(
            success=False,
            message="This confirmation_id has already been used. Call preview_order for a new order.",
            violations=[{"code": "CONFIRMATION_ALREADY_USED", "message": "confirmation_id is single-use."}],
        )

    if _parse_iso(tok["expires_at"]) <= _now_utc():
        return PlaceOrderOutput(
            success=False,
            message="This confirmation_id has expired (5-minute limit). Please run preview_order again.",
            violations=[{"code": "CONFIRMATION_EXPIRED", "message": "confirmation_id expired."}],
        )

    cart = get_or_create_cart_row(user)
    raw_items = fetch_cart_raw_items(str(cart["id"]))
    cart_out = build_cart_output(user, cart)

    if str(tok["cart_id"]) != cart_out.cart_id or int(tok["cart_version"]) != cart_out.cart_version:
        return PlaceOrderOutput(
            success=False,
            message="Your cart changed after preview_order. Please call preview_order again and re-confirm.",
            violations=[{"code": "CART_MODIFIED", "message": "Cart was modified after confirmation was created."}],
        )

    snapshot_hash = compute_cart_snapshot_hash(
        cart_id=cart_out.cart_id,
        cart_version=cart_out.cart_version,
        items=[
            {
                "dish_id": i.dish_id,
                "restaurant_id": i.restaurant_id,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
            }
            for i in cart_out.items
        ],
        delivery_address=cart_out.delivery_address,
    )
    if snapshot_hash != tok["cart_snapshot_hash"]:
        return PlaceOrderOutput(
            success=False,
            message="Cart contents or delivery details changed after preview. Please run preview_order again.",
            violations=[{"code": "CART_MODIFIED", "message": "Cart snapshot mismatch."}],
        )

    # Re-validate all diet, allergen, and restaurant-open constraints right before ordering
    violations = _revalidate_cart_items(user, raw_items)
    if violations:
        return PlaceOrderOutput(
            success=False,
            message=violations[0]["message"],
            violations=violations,
        )

    # Enforce second explicit confirmation above ₹2,000
    needs_hv = bool(tok.get("requires_high_value_confirm")) or (
        cart_out.total_amount > settings.high_value_threshold_inr
    )
    is_hv_confirmed = bool(high_value_confirmed) or bool(tok.get("high_value_confirmed"))
    if needs_hv and not is_hv_confirmed:
        return PlaceOrderOutput(
            success=False,
            requires_high_value_confirm=True,
            message=(
                f"Order total (₹{cart_out.total_amount}) exceeds ₹{settings.high_value_threshold_inr}. "
                "Please ask the user to confirm this high-value order again, then call place_order "
                "with high_value_confirmed=true."
            ),
            violations=[
                {
                    "code": "HIGH_VALUE_CONFIRMATION_REQUIRED",
                    "message": f"Additional confirmation required above ₹{settings.high_value_threshold_inr}.",
                }
            ],
        )

    # Atomically consume confirmation_id using RPC (single-use guarantee under concurrency)
    consumed_ok = False
    try:
        rpc_res = client.rpc(
            "consume_confirmation_token",
            {
                "p_confirmation_id": clean_conf_id,
                "p_user_id": user_id,
                "p_cart_id": cart_out.cart_id,
                "p_cart_version": cart_out.cart_version,
                "p_cart_snapshot_hash": snapshot_hash,
            },
        ).execute()
        consumed_ok = bool(rpc_res.data)
    except Exception:
        # Fallback conditional update if RPC wasn't deployed
        upd_res = (
            client.table("confirmation_tokens")
            .update({"used_at": _now_utc().isoformat()})
            .eq("id", clean_conf_id)
            .eq("user_id", user_id)
            .is_("used_at", "null")
            .execute()
        )
        consumed_ok = bool(upd_res.data)

    if not consumed_ok:
        return PlaceOrderOutput(
            success=False,
            message="Confirmation ID could not be consumed (already used or expired).",
            violations=[{"code": "CONFIRMATION_ALREADY_USED", "message": "Confirmation already used or expired."}],
        )

    order_id = f"ORD-{secrets.token_hex(4).upper()}"
    now_iso = _now_utc().isoformat()
    order_res = (
        client.table("orders")
        .insert(
            {
                "id": order_id,
                "user_id": user_id,
                "restaurant_id": cart_out.restaurant_id,
                "confirmation_id": clean_conf_id,
                "status": "confirmed",
                "subtotal": cart_out.subtotal,
                "delivery_fee": cart_out.delivery_fee,
                "taxes": cart_out.taxes,
                "total_amount": cart_out.total_amount,
                "eta_minutes": cart_out.eta_minutes or 25,
                "delivery_address": cart_out.delivery_address,
                "delivery_lat": cart.get("delivery_lat") or user.get("default_lat"),
                "delivery_lng": cart.get("delivery_lng") or user.get("default_lng"),
                "placed_at": now_iso,
                "updated_at": now_iso,
            }
        )
        .execute()
    )
    order_row = order_res.data[0]

    order_items_rows = [
        {
            "order_id": order_id,
            "dish_id": i.dish_id,
            "restaurant_id": i.restaurant_id,
            "dish_name": i.dish_name,
            "quantity": i.quantity,
            "unit_price": i.unit_price,
            "line_total": i.line_total,
        }
        for i in cart_out.items
    ]
    inserted_items = client.table("order_items").insert(order_items_rows).execute().data or order_items_rows

    # Clear cart & bump version after successful order creation
    client.table("cart_items").delete().eq("cart_id", cart_out.cart_id).execute()
    _bump_cart_version(cart_out.cart_id, cart_out.cart_version)

    order_out = _build_order_output(order_row, inserted_items)
    return PlaceOrderOutput(
        success=True,
        message=f"Order {order_id} placed successfully! Total ₹{order_out.total_amount}, ETA ~{order_out.eta_minutes} min.",
        order=order_out,
    )


def track_order(user: dict[str, Any], order_id: str) -> TrackOrderOutput:
    client = get_supabase_client()
    clean_id = order_id.strip().upper()
    res = (
        client.table("orders")
        .select("*")
        .eq("id", clean_id)
        .eq("user_id", str(user["id"]))
        .limit(1)
        .execute()
    )
    if not res.data:
        return TrackOrderOutput(
            success=False,
            message=f"Order '{order_id}' not found for your account.",
        )
    order_out = _build_order_output(res.data[0])
    return TrackOrderOutput(
        success=True,
        message=f"Order {order_out.order_id} is currently '{order_out.status}'"
        + (
            f" (ETA ~{order_out.remaining_minutes} min remaining)."
            if order_out.remaining_minutes is not None
            else "."
        ),
        order=order_out,
    )


def cancel_order(user: dict[str, Any], order_id: str) -> CancelOrderOutput:
    client = get_supabase_client()
    clean_id = order_id.strip().upper()
    res = (
        client.table("orders")
        .select("*")
        .eq("id", clean_id)
        .eq("user_id", str(user["id"]))
        .limit(1)
        .execute()
    )
    if not res.data:
        return CancelOrderOutput(
            success=False,
            message=f"Order '{order_id}' not found for your account.",
        )
    row = res.data[0]
    sim_status, _ = _simulate_status(row)
    if sim_status == "cancelled":
        return CancelOrderOutput(
            success=False,
            message=f"Order {clean_id} is already cancelled.",
            order=_build_order_output(row),
        )
    if sim_status in ("out_for_delivery", "delivered"):
        return CancelOrderOutput(
            success=False,
            message=f"Order {clean_id} cannot be cancelled because it is already '{sim_status}'.",
            order=_build_order_output(row),
        )
    now_iso = _now_utc().isoformat()
    upd = (
        client.table("orders")
        .update({"status": "cancelled", "cancelled_at": now_iso, "updated_at": now_iso})
        .eq("id", clean_id)
        .eq("user_id", str(user["id"]))
        .execute()
    )
    return CancelOrderOutput(
        success=True,
        message=f"Order {clean_id} has been cancelled.",
        order=_build_order_output(upd.data[0]),
    )


def list_orders(user: dict[str, Any], limit: int = 20) -> list[OrderOutput]:
    client = get_supabase_client()
    rows = (
        client.table("orders")
        .select("*")
        .eq("user_id", str(user["id"]))
        .order("placed_at", desc=True)
        .limit(limit)
        .execute()
        .data
        or []
    )
    return [_build_order_output(r) for r in rows]
