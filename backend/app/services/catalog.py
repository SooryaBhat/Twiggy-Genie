from __future__ import annotations

from typing import Any

from app.db import get_supabase_client
from app.schemas import (
    DishSummary,
    GetMenuOutput,
    RestaurantSummary,
    SearchRestaurantsOutput,
)
from app.services.guardrails import (
    calculate_eta_minutes,
    find_allergen_conflicts,
    is_diet_compatible,
    normalize_allergens,
    normalize_diet,
    sanitize_untrusted_text,
)


def _format_restaurant(
    row: dict[str, Any],
    user: dict[str, Any] | None = None,
    avg_prep: int = 18,
    matching_dishes: list[dict[str, Any]] | None = None,
) -> RestaurantSummary:
    eta_info = calculate_eta_minutes(
        prep_minutes=avg_prep,
        rest_lat=row.get("lat"),
        rest_lng=row.get("lng"),
        user_lat=(user or {}).get("default_lat"),
        user_lng=(user or {}).get("default_lng"),
        city=(user or {}).get("city") or row.get("city"),
    )
    sample = []
    if matching_dishes:
        for d in matching_dishes[:4]:
            sample.append(
                {
                    "id": d["id"],
                    "name": d["name"],
                    "price": d["price"],
                    "veg_type": d["veg_type"],
                    "jain_friendly": bool(d["jain_friendly"]),
                    "spice_level": d["spice_level"],
                    "allergens": d.get("allergens") or [],
                    "prep_minutes": d["prep_minutes"],
                    "rating": float(d["rating"]),
                }
            )
    return RestaurantSummary(
        id=row["id"],
        name=row["name"],
        city=row["city"],
        cuisine=row["cuisine"],
        # Defensively sanitize untrusted descriptions before returning to LLM / clients
        description=sanitize_untrusted_text(row.get("description")),
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        rating=float(row["rating"]),
        open_hours=row["open_hours"],
        is_open=bool(row["is_open"]),
        price_band=int(row["price_band"]),
        estimated_eta_minutes=eta_info["eta_minutes"],
        distance_km=eta_info["distance_km"],
        matching_dish_count=len(matching_dishes) if matching_dishes is not None else None,
        sample_dishes=sample,
    )


def _format_dish(
    d: dict[str, Any],
    restaurant: dict[str, Any] | None,
    user: dict[str, Any] | None,
) -> DishSummary:
    eta_info = None
    if restaurant:
        eta_info = calculate_eta_minutes(
            prep_minutes=int(d["prep_minutes"]),
            rest_lat=restaurant.get("lat"),
            rest_lng=restaurant.get("lng"),
            user_lat=(user or {}).get("default_lat"),
            user_lng=(user or {}).get("default_lng"),
            city=(user or {}).get("city") or restaurant.get("city"),
        )
    return DishSummary(
        id=d["id"],
        restaurant_id=d["restaurant_id"],
        restaurant_name=restaurant["name"] if restaurant else None,
        name=d["name"],
        veg_type=d["veg_type"],
        jain_friendly=bool(d["jain_friendly"]),
        spice_level=int(d["spice_level"]),
        allergens=normalize_allergens(d.get("allergens")),
        price=int(d["price"]),
        prep_minutes=int(d["prep_minutes"]),
        rating=float(d["rating"]),
        eta_minutes=eta_info["eta_minutes"] if eta_info else None,
        distance_km=eta_info["distance_km"] if eta_info else None,
    )


def search_restaurants(
    user: dict[str, Any],
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_eta_minutes: int | None = None,
    open_only: bool = True,
    limit: int = 10,
) -> SearchRestaurantsOutput:
    """
    Search restaurants with automatic dietary & allergen safety filtering based on user profile.
    """
    client = get_supabase_client()
    effective_city = (city if city is not None else user.get("city") or "").strip() or None
    user_diet = normalize_diet(user.get("diet") or "nonveg")
    user_allergens = normalize_allergens(user.get("allergens"))

    q = client.table("restaurants").select("*")
    if effective_city:
        q = q.ilike("city", effective_city)
    if cuisine and cuisine.strip():
        q = q.ilike("cuisine", f"%{cuisine.strip()}%")
    if open_only:
        q = q.eq("is_open", True)

    rest_rows = q.execute().data or []
    if not rest_rows:
        return SearchRestaurantsOutput(
            query=query,
            city=effective_city,
            count=0,
            restaurants=[],
            message=(
                f"No {'open ' if open_only else ''}restaurants found"
                + (f" in {effective_city}" if effective_city else "")
                + (f" matching cuisine '{cuisine}'" if cuisine else "")
                + ". Supported dataset cities: Bengaluru, Mumbai, Delhi, Hyderabad, Pune, Chennai."
            ),
        )

    rest_ids = [r["id"] for r in rest_rows]
    # Fetch dishes for these restaurants in chunks to stay comfortably under URL/row limits
    dishes_by_rest: dict[str, list[dict[str, Any]]] = {rid: [] for rid in rest_ids}
    chunk_size = 20
    for i in range(0, len(rest_ids), chunk_size):
        batch_ids = rest_ids[i : i + chunk_size]
        d_rows = (
            client.table("dishes")
            .select("*")
            .in_("restaurant_id", batch_ids)
            .range(0, 1000)
            .execute()
            .data
            or []
        )
        for d in d_rows:
            dishes_by_rest.setdefault(d["restaurant_id"], []).append(d)

    q_lower = (query or "").strip().lower()
    results: list[tuple[float, RestaurantSummary]] = []

    for r in rest_rows:
        r_dishes = dishes_by_rest.get(r["id"], [])
        # Guardrail: strictly filter dishes by user diet & allergens
        safe_dishes = [
            d
            for d in r_dishes
            if is_diet_compatible(user_diet, d["veg_type"], bool(d["jain_friendly"]))
            and not find_allergen_conflicts(user_allergens, d.get("allergens"))
        ]

        # Apply optional dish-level filters
        filtered_dishes = safe_dishes
        if max_price is not None:
            filtered_dishes = [d for d in filtered_dishes if int(d["price"]) <= max_price]
        if min_spice is not None:
            filtered_dishes = [d for d in filtered_dishes if int(d["spice_level"]) >= min_spice]
        if max_eta_minutes is not None:
            filtered_dishes = [
                d
                for d in filtered_dishes
                if calculate_eta_minutes(
                    int(d["prep_minutes"]),
                    r.get("lat"),
                    r.get("lng"),
                    user.get("default_lat"),
                    user.get("default_lng"),
                    user.get("city") or r.get("city"),
                )["eta_minutes"]
                <= max_eta_minutes
            ]

        name_or_cuisine_match = False
        if q_lower:
            name_or_cuisine_match = (
                q_lower in r["name"].lower()
                or q_lower in r["cuisine"].lower()
                or q_lower in r["id"].lower()
            )
            dish_matches = [d for d in filtered_dishes if q_lower in d["name"].lower()]
            if not name_or_cuisine_match and not dish_matches:
                continue
            final_dishes = dish_matches if dish_matches else filtered_dishes
        else:
            final_dishes = filtered_dishes

        if (max_price is not None or min_spice is not None or max_eta_minutes is not None) and not final_dishes:
            continue
        if not final_dishes and (user_diet == "jain" or user_allergens):
            # Don't suggest restaurants with zero safe dishes for strict diets/allergens
            continue

        avg_prep = (
            int(round(sum(int(d["prep_minutes"]) for d in final_dishes) / len(final_dishes)))
            if final_dishes
            else 18
        )
        final_dishes_sorted = sorted(
            final_dishes, key=lambda x: (-float(x["rating"]), int(x["price"]))
        )
        summary = _format_restaurant(r, user=user, avg_prep=avg_prep, matching_dishes=final_dishes_sorted)
        score = float(r["rating"]) + (1.5 if name_or_cuisine_match else 0.0) + min(len(final_dishes), 10) * 0.05
        results.append((score, summary))

    results.sort(key=lambda pair: -pair[0])
    capped = [item[1] for item in results[: max(1, min(limit, 30))]]

    msg = None
    if not capped:
        msg = (
            "No matching open restaurants have safe dishes for your dietary/allergen "
            "preferences and filters. Try relaxing price, spice, or ETA filters."
        )

    return SearchRestaurantsOutput(
        query=query,
        city=effective_city,
        count=len(capped),
        restaurants=capped,
        message=msg,
    )


def get_menu(
    user: dict[str, Any],
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_eta_minutes: int | None = None,
    sort_by: str = "rating",
) -> GetMenuOutput:
    """
    Fetch menu for a specific restaurant ID (e.g., R001), ALWAYS enforcing
    the authenticated user's diet and allergen restrictions.
    """
    client = get_supabase_client()
    rid = restaurant_id.strip().upper()
    r_res = client.table("restaurants").select("*").eq("id", rid).limit(1).execute()
    if not r_res.data:
        raise LookupError(f"Restaurant '{restaurant_id}' not found.")
    restaurant = r_res.data[0]

    user_diet = normalize_diet(user.get("diet") or "nonveg")
    user_allergens = normalize_allergens(user.get("allergens"))

    raw_dishes = (
        client.table("dishes")
        .select("*")
        .eq("restaurant_id", rid)
        .execute()
        .data
        or []
    )

    safe_dishes: list[DishSummary] = []
    filtered_out = 0
    q_lower = (query or "").strip().lower()

    for d in raw_dishes:
        if not is_diet_compatible(user_diet, d["veg_type"], bool(d["jain_friendly"])):
            filtered_out += 1
            continue
        if find_allergen_conflicts(user_allergens, d.get("allergens")):
            filtered_out += 1
            continue
        if q_lower and q_lower not in d["name"].lower():
            continue
        if max_price is not None and int(d["price"]) > max_price:
            continue
        if min_spice is not None and int(d["spice_level"]) < min_spice:
            continue
        formatted = _format_dish(d, restaurant=restaurant, user=user)
        if max_eta_minutes is not None and (formatted.eta_minutes or 999) > max_eta_minutes:
            continue
        safe_dishes.append(formatted)

    if sort_by == "price_asc":
        safe_dishes.sort(key=lambda x: (x.price, -x.rating))
    elif sort_by == "price_desc":
        safe_dishes.sort(key=lambda x: (-x.price, -x.rating))
    elif sort_by == "spice_desc":
        safe_dishes.sort(key=lambda x: (-x.spice_level, -x.rating))
    elif sort_by == "eta_asc":
        safe_dishes.sort(key=lambda x: (x.eta_minutes or 999, -x.rating))
    else:
        safe_dishes.sort(key=lambda x: (-x.rating, x.price))

    notes = []
    if not restaurant.get("is_open"):
        notes.append(f"NOTE: {restaurant['name']} is currently CLOSED and cannot accept new orders.")
    if filtered_out:
        notes.append(
            f"{filtered_out} dish(es) were hidden to respect your diet ({user_diet})"
            + (f" and allergen exclusions ({', '.join(user_allergens)})" if user_allergens else "")
            + "."
        )

    return GetMenuOutput(
        restaurant=_format_restaurant(restaurant, user=user),
        diet_applied=user_diet,
        allergens_excluded=user_allergens,
        dish_count=len(safe_dishes),
        dishes=safe_dishes,
        filtered_out_count=filtered_out,
        message=" ".join(notes) if notes else None,
    )
