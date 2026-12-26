from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.agent import genie as genie_agent
from app.config import get_settings
from app.db import get_supabase_client
from app.mcp_server import mcp_app, mcp_server
from app.schemas import (
    AddToCartOutput,
    AddToCartRequest,
    AuthSessionResponse,
    CancelOrderOutput,
    CartOutput,
    ChatRequest,
    DemoSessionRequest,
    EvalTokenRequest,
    EvalTokenResponse,
    GetMenuOutput,
    LoginRequest,
    OrderOutput,
    PlaceOrderOutput,
    PlaceOrderRequest,
    PreviewOrderOutput,
    PreviewOrderRequest,
    ProfileUpdateRequest,
    SearchRestaurantsOutput,
    SignupRequest,
    TrackOrderOutput,
    UserProfile,
)
from app.services import auth as auth_service
from app.services import cart as cart_service
from app.services import catalog as catalog_service
from app.services import orders as orders_service

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Properly manage the MCP Streamable HTTP session manager lifecycle
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API & MCP Server",
    version="1.0.0",
    description=(
        "Twiggy Commerce Backend + Official MCP Streamable HTTP Server (/mcp) + "
        "Genie Gemini AI Ordering Assistant."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list + ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _extract_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.strip().split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def get_current_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    token = _extract_bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Bearer token in Authorization header.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    user_row = auth_service.get_user_row_by_token(token)
    if not user_row:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user_row


# --- Health ---

@app.get("/api/health")
def health_check():
    db_ok = False
    restaurant_count = None
    try:
        client = get_supabase_client()
        res = client.table("restaurants").select("id", count="exact").limit(1).execute()
        db_ok = True
        restaurant_count = res.count
    except Exception:
        db_ok = False
    return {
        "status": "ok" if db_ok else "degraded",
        "database_connected": db_ok,
        "restaurant_count": restaurant_count,
        "mcp_endpoint": "/mcp",
        "gemini_model": settings.gemini_model,
    }


# --- Required Evaluation Token Endpoint (Exact Contract) ---

@app.post("/api/eval/token", response_model=EvalTokenResponse)
def create_eval_token(payload: EvalTokenRequest):
    token = auth_service.create_eval_user_and_token(
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
    )
    return EvalTokenResponse(token=token)


# --- User Auth & Profile ---

@app.post("/api/auth/signup", response_model=AuthSessionResponse)
def signup(payload: SignupRequest):
    try:
        token, profile = auth_service.signup_user(
            email=payload.email,
            password=payload.password,
            display_name=payload.display_name,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            budget=payload.budget,
            default_address=payload.default_address,
        )
        return AuthSessionResponse(token=token, user=profile)
    except auth_service.AuthError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/auth/login", response_model=AuthSessionResponse)
def login(payload: LoginRequest):
    try:
        token, profile = auth_service.login_user(payload.email, payload.password)
        return AuthSessionResponse(token=token, user=profile)
    except auth_service.AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc))


@app.post("/api/auth/demo", response_model=AuthSessionResponse)
def start_demo_session(payload: DemoSessionRequest):
    token, profile = auth_service.create_demo_session(
        display_name=payload.display_name,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        default_address=payload.default_address,
    )
    return AuthSessionResponse(token=token, user=profile)


@app.post("/api/auth/logout")
def logout(authorization: str | None = Header(default=None)):
    token = _extract_bearer_token(authorization)
    if token:
        auth_service.revoke_token(token)
    return {"success": True}


@app.get("/api/profile", response_model=UserProfile)
def get_profile(user: dict[str, Any] = Depends(get_current_user)):
    return auth_service._row_to_profile(user)


@app.patch("/api/profile", response_model=UserProfile)
def update_profile(payload: ProfileUpdateRequest, user: dict[str, Any] = Depends(get_current_user)):
    return auth_service.update_user_profile(
        user_id=str(user["id"]),
        display_name=payload.display_name,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        default_address=payload.default_address,
    )


# --- Catalog ---

@app.get("/api/restaurants", response_model=SearchRestaurantsOutput)
def list_restaurants(
    query: str | None = Query(default=None),
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    open_only: bool = Query(default=True),
    limit: int = Query(default=10, ge=1, le=30),
    user: dict[str, Any] = Depends(get_current_user),
):
    return catalog_service.search_restaurants(
        user=user,
        query=query,
        city=city,
        cuisine=cuisine,
        max_price=max_price,
        min_spice=min_spice,
        max_eta_minutes=max_eta_minutes,
        open_only=open_only,
        limit=limit,
    )


@app.get("/api/restaurants/{restaurant_id}/menu", response_model=GetMenuOutput)
def restaurant_menu(
    restaurant_id: str,
    query: str | None = Query(default=None),
    max_price: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    sort_by: str = Query(default="rating"),
    user: dict[str, Any] = Depends(get_current_user),
):
    try:
        return catalog_service.get_menu(
            user=user,
            restaurant_id=restaurant_id,
            query=query,
            max_price=max_price,
            min_spice=min_spice,
            max_eta_minutes=max_eta_minutes,
            sort_by=sort_by,
        )
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


# --- Cart ---

@app.get("/api/cart", response_model=CartOutput)
def get_cart(user: dict[str, Any] = Depends(get_current_user)):
    return cart_service.view_cart(user)


@app.post("/api/cart/items", response_model=AddToCartOutput)
def add_cart_item(payload: AddToCartRequest, user: dict[str, Any] = Depends(get_current_user)):
    result = cart_service.add_to_cart(
        user=user,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        replace_quantity=payload.replace_quantity,
    )
    return result


@app.patch("/api/cart/items/{dish_id}", response_model=AddToCartOutput)
def update_cart_item(
    dish_id: str,
    quantity: int = Query(ge=0, le=50),
    user: dict[str, Any] = Depends(get_current_user),
):
    return cart_service.update_cart_item_quantity(user=user, dish_id=dish_id, quantity=quantity)


@app.delete("/api/cart/items/{dish_id}", response_model=AddToCartOutput)
def remove_cart_item(dish_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return cart_service.remove_from_cart(user=user, dish_id=dish_id)


@app.delete("/api/cart", response_model=CartOutput)
def clear_user_cart(user: dict[str, Any] = Depends(get_current_user)):
    return cart_service.clear_cart(user)


# --- Orders ---

@app.post("/api/orders/preview", response_model=PreviewOrderOutput)
def preview_user_order(payload: PreviewOrderRequest, user: dict[str, Any] = Depends(get_current_user)):
    return orders_service.preview_order(
        user=user,
        delivery_address=payload.delivery_address,
        high_value_confirmed=payload.high_value_confirmed,
    )


@app.post("/api/orders/place", response_model=PlaceOrderOutput)
def place_user_order(payload: PlaceOrderRequest, user: dict[str, Any] = Depends(get_current_user)):
    return orders_service.place_order(
        user=user,
        confirmation_id=payload.confirmation_id,
        high_value_confirmed=payload.high_value_confirmed,
    )


@app.get("/api/orders", response_model=list[OrderOutput])
def get_user_orders(user: dict[str, Any] = Depends(get_current_user)):
    return orders_service.list_orders(user)


@app.get("/api/orders/{order_id}", response_model=TrackOrderOutput)
def get_order_status(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return orders_service.track_order(user=user, order_id=order_id)


@app.post("/api/orders/{order_id}/cancel", response_model=CancelOrderOutput)
def cancel_user_order(order_id: str, user: dict[str, Any] = Depends(get_current_user)):
    return orders_service.cancel_order(user=user, order_id=order_id)


# --- Genie AI Chat (SSE Streaming) ---

@app.post("/api/chat")
async def chat_with_genie(payload: ChatRequest, user: dict[str, Any] = Depends(get_current_user)):
    return StreamingResponse(
        genie_agent.stream_genie_response(
            user=user,
            message=payload.message,
            session_id=payload.session_id,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/chat/history")
def chat_history(
    session_id: str = Query(default="default"),
    user: dict[str, Any] = Depends(get_current_user),
):
    return {"messages": genie_agent.load_chat_history(str(user["id"]), session_id)}


@app.delete("/api/chat/history")
def reset_chat_history(
    session_id: str = Query(default="default"),
    user: dict[str, Any] = Depends(get_current_user),
):
    genie_agent.clear_chat_history(str(user["id"]), session_id)
    return {"success": True}


# --- Route BOTH /mcp and /mcp/ directly to official MCP Streamable HTTP app ---
# Implemented as a raw ASGI middleware so Starlette never wraps it as a Request handler
# and clients never hit a 307 trailing-slash redirect on POST /mcp.

class _MCPMountMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            if path == "/mcp" or path.startswith("/mcp/"):
                new_scope = dict(scope)
                rewritten = path[4:] or "/"
                if not rewritten.startswith("/"):
                    rewritten = "/" + rewritten
                new_scope["path"] = rewritten
                new_scope["raw_path"] = rewritten.encode("utf-8")
                await mcp_app(new_scope, receive, send)
                return
        await self.app(scope, receive, send)


app.add_middleware(_MCPMountMiddleware)
