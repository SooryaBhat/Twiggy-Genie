from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

from app.config import get_settings
from app.db import get_supabase_client
from app.schemas import UserProfile
from app.services.guardrails import (
    CITY_COORDS,
    normalize_allergens,
    normalize_diet,
)


class AuthError(ValueError):
    """Raised for authentication or authorization failures."""


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256${salt.hex()}${dk.hex()}"


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, salt_hex, dk_hex = stored_hash.split("$", 2)
        if algo != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(dk_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _row_to_profile(row: dict[str, Any]) -> UserProfile:
    return UserProfile(
        id=str(row["id"]),
        email=row.get("email"),
        display_name=row.get("display_name") or "Twiggy User",
        diet=normalize_diet(row.get("diet") or "nonveg"),  # type: ignore[arg-type]
        allergens=normalize_allergens(row.get("allergens")),
        city=row.get("city") or "Bengaluru",
        budget=row.get("budget"),
        default_address=row.get("default_address"),
        account_type=row.get("account_type") or "user",
    )


def _issue_token(user_id: str, label: str, ttl_hours: int) -> str:
    client = get_supabase_client()
    raw_token = f"twg_{secrets.token_urlsafe(32)}"
    token_hash = _hash_token(raw_token)
    expires_at = (datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).isoformat()
    client.table("auth_tokens").insert(
        {
            "token_hash": token_hash,
            "user_id": user_id,
            "label": label,
            "expires_at": expires_at,
            "revoked": False,
        }
    ).execute()
    return raw_token


def _default_coords_for_city(city: str) -> tuple[float | None, float | None]:
    return CITY_COORDS.get((city or "").strip().lower(), (None, None))


def create_eval_user_and_token(
    diet: str,
    allergens: list[str] | None,
    city: str,
    budget: int | None = None,
) -> str:
    """
    Implements POST /api/eval/token contract:
    Creates a fresh isolated user profile and returns a Bearer token valid for MCP & REST.
    """
    settings = get_settings()
    client = get_supabase_client()
    norm_diet = normalize_diet(diet)
    norm_allergens = normalize_allergens(allergens)
    clean_city = city.strip()
    lat, lng = _default_coords_for_city(clean_city)

    res = (
        client.table("users")
        .insert(
            {
                "display_name": f"Eval User ({norm_diet}, {clean_city})",
                "diet": norm_diet,
                "allergens": norm_allergens,
                "city": clean_city,
                "budget": budget,
                "default_lat": lat,
                "default_lng": lng,
                "default_address": f"{clean_city} City Center",
                "account_type": "eval",
            }
        )
        .execute()
    )
    user_row = res.data[0]
    return _issue_token(str(user_row["id"]), label="eval", ttl_hours=settings.eval_token_ttl_hours)


def create_demo_session(
    display_name: str,
    diet: str,
    allergens: list[str] | None,
    city: str,
    budget: int | None = None,
    default_address: str | None = None,
) -> tuple[str, UserProfile]:
    settings = get_settings()
    client = get_supabase_client()
    norm_diet = normalize_diet(diet)
    norm_allergens = normalize_allergens(allergens)
    clean_city = city.strip()
    lat, lng = _default_coords_for_city(clean_city)

    res = (
        client.table("users")
        .insert(
            {
                "display_name": display_name.strip() or "Demo Guest",
                "diet": norm_diet,
                "allergens": norm_allergens,
                "city": clean_city,
                "budget": budget,
                "default_lat": lat,
                "default_lng": lng,
                "default_address": default_address or f"{clean_city} City Center",
                "account_type": "demo",
            }
        )
        .execute()
    )
    user_row = res.data[0]
    token = _issue_token(str(user_row["id"]), label="demo", ttl_hours=settings.session_token_ttl_hours)
    return token, _row_to_profile(user_row)


def signup_user(
    email: str,
    password: str,
    display_name: str,
    diet: str,
    allergens: list[str] | None,
    city: str,
    budget: int | None = None,
    default_address: str | None = None,
) -> tuple[str, UserProfile]:
    settings = get_settings()
    client = get_supabase_client()
    clean_email = email.strip().lower()
    if "@" not in clean_email or "." not in clean_email.split("@")[-1]:
        raise AuthError("Please enter a valid email address.")

    existing = client.table("users").select("id").eq("email", clean_email).limit(1).execute()
    if existing.data:
        raise AuthError("An account with this email already exists.")

    norm_diet = normalize_diet(diet)
    norm_allergens = normalize_allergens(allergens)
    clean_city = city.strip()
    lat, lng = _default_coords_for_city(clean_city)

    res = (
        client.table("users")
        .insert(
            {
                "email": clean_email,
                "password_hash": _hash_password(password),
                "display_name": display_name.strip() or clean_email.split("@")[0],
                "diet": norm_diet,
                "allergens": norm_allergens,
                "city": clean_city,
                "budget": budget,
                "default_lat": lat,
                "default_lng": lng,
                "default_address": default_address or f"{clean_city} City Center",
                "account_type": "user",
            }
        )
        .execute()
    )
    user_row = res.data[0]
    token = _issue_token(str(user_row["id"]), label="session", ttl_hours=settings.session_token_ttl_hours)
    return token, _row_to_profile(user_row)


def login_user(email: str, password: str) -> tuple[str, UserProfile]:
    settings = get_settings()
    client = get_supabase_client()
    clean_email = email.strip().lower()
    res = client.table("users").select("*").eq("email", clean_email).limit(1).execute()
    if not res.data:
        raise AuthError("Invalid email or password.")
    user_row = res.data[0]
    if not user_row.get("password_hash") or not _verify_password(password, user_row["password_hash"]):
        raise AuthError("Invalid email or password.")
    token = _issue_token(str(user_row["id"]), label="session", ttl_hours=settings.session_token_ttl_hours)
    return token, _row_to_profile(user_row)


def get_user_row_by_token(raw_token: str | None) -> dict[str, Any] | None:
    if not raw_token or not raw_token.strip():
        return None
    client = get_supabase_client()
    token_hash = _hash_token(raw_token.strip())
    tok_res = (
        client.table("auth_tokens")
        .select("user_id, expires_at, revoked")
        .eq("token_hash", token_hash)
        .limit(1)
        .execute()
    )
    if not tok_res.data:
        return None
    tok = tok_res.data[0]
    if tok.get("revoked"):
        return None
    exp = tok.get("expires_at")
    if exp:
        exp_dt = datetime.fromisoformat(str(exp).replace("Z", "+00:00"))
        if exp_dt <= datetime.now(timezone.utc):
            return None
    user_res = client.table("users").select("*").eq("id", tok["user_id"]).limit(1).execute()
    if not user_res.data:
        return None
    return user_res.data[0]


def get_profile_by_token(raw_token: str | None) -> UserProfile | None:
    row = get_user_row_by_token(raw_token)
    return _row_to_profile(row) if row else None


def update_user_profile(
    user_id: str,
    display_name: str | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    budget: int | None = None,
    default_address: str | None = None,
) -> UserProfile:
    client = get_supabase_client()
    updates: dict[str, Any] = {"updated_at": datetime.now(timezone.utc).isoformat()}
    if display_name is not None:
        updates["display_name"] = display_name.strip()
    if diet is not None:
        updates["diet"] = normalize_diet(diet)
    if allergens is not None:
        updates["allergens"] = normalize_allergens(allergens)
    if city is not None:
        clean_city = city.strip()
        updates["city"] = clean_city
        lat, lng = _default_coords_for_city(clean_city)
        if lat is not None:
            updates["default_lat"] = lat
            updates["default_lng"] = lng
    if budget is not None:
        updates["budget"] = budget
    if default_address is not None:
        updates["default_address"] = default_address.strip()

    res = client.table("users").update(updates).eq("id", user_id).execute()
    if not res.data:
        raise AuthError("User not found.")
    return _row_to_profile(res.data[0])


def revoke_token(raw_token: str) -> None:
    client = get_supabase_client()
    client.table("auth_tokens").update({"revoked": True}).eq(
        "token_hash", _hash_token(raw_token.strip())
    ).execute()
