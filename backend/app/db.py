from __future__ import annotations

from functools import lru_cache

from supabase import Client, create_client

from app.config import get_settings


class DatabaseNotConfiguredError(RuntimeError):
    pass


@lru_cache
def get_supabase_client() -> Client:
    settings = get_settings()
    if not settings.supabase_url or not settings.effective_supabase_key:
        raise DatabaseNotConfiguredError(
            "SUPABASE_URL and SUPABASE_SECRET_KEY must be configured in .env"
        )
    return create_client(settings.supabase_url, settings.effective_supabase_key)
