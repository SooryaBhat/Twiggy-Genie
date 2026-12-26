"""
End-to-end live integration tests for Twiggy Commerce REST API and
Twiggy MCP Server (/mcp, Streamable HTTP) using the official MCP client.

Run when the backend server is up (or let the test spawn uvicorn automatically):
    python -m pytest backend/tests/test_mcp_and_api_live.py -v
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DIR = ROOT_DIR / "backend"
BASE_URL = os.getenv("TWIGGY_TEST_BASE_URL", "http://127.0.0.1:8009")
MCP_URL = f"{BASE_URL}/mcp"

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _wait_for_health(url: str, timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{url}/api/health", timeout=3.0)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError(f"Server did not become healthy at {url}")


@pytest.fixture(scope="module")
def live_server():
    # Use external server if already reachable
    if os.getenv("TWIGGY_TEST_BASE_URL"):
        health = _wait_for_health(BASE_URL, timeout=10)
        yield health
        return

    env = os.environ.copy()
    env["PYTHONPATH"] = str(BACKEND_DIR)
    env["PUBLIC_BASE_URL"] = BASE_URL
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8009"],
        cwd=str(BACKEND_DIR),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        health = _wait_for_health(BASE_URL, timeout=25)
        yield health
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _get_eval_token(diet: str, allergens: list[str], city: str, budget: int | None = None) -> str:
    payload = {"diet": diet, "allergens": allergens, "city": city}
    if budget is not None:
        payload["budget"] = budget
    r = httpx.post(f"{BASE_URL}/api/eval/token", json=payload, timeout=15)
    assert r.status_code == 200, r.text
    data = r.json()
    assert "token" in data and isinstance(data["token"], str) and len(data["token"]) > 10
    return data["token"]


def _parse_tool_result(res) -> dict:
    if getattr(res, "structuredContent", None):
        return res.structuredContent
    assert res.content, "Empty tool result"
    text = res.content[0].text
    return json.loads(text)


def test_eval_token_accepts_mangalore_and_plural_allergens(live_server):
    if not live_server.get("database_connected"):
        pytest.skip("Supabase schema not yet applied / seeded.")
    token = _get_eval_token("veg", ["peanuts"], "Mangalore", 500)
    r = httpx.get(
        f"{BASE_URL}/api/restaurants",
        headers={"Authorization": f"Bearer {token}"},
        timeout=15,
    )
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 0  # gracefully empty for city outside dataset


def test_mcp_requires_bearer_token(live_server):
    if not live_server.get("database_connected"):
        pytest.skip("Supabase schema not yet applied / seeded.")
    r = httpx.post(
        MCP_URL,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
        headers={"Accept": "application/json, text/event-stream"},
        timeout=10,
    )
    assert r.status_code == 401


@pytest.mark.asyncio
async def test_mcp_full_flow_guardrails_and_confirmation_security(live_server):
    if not live_server.get("database_connected"):
        pytest.skip("Supabase schema not yet applied / seeded.")

    # User A: veg, peanut allergy (plural alias!), Bengaluru
    token_a = _get_eval_token("veg", ["peanuts"], "Bengaluru", 500)
    # User B: jain, no allergens, Bengaluru
    token_b = _get_eval_token("jain", [], "Bengaluru", 3000)

    # 1. Connect User A via official MCP Streamable HTTP client
    async with create_mcp_http_client(
        headers={"Authorization": f"Bearer {token_a}"}
    ) as http_client:
        async with streamable_http_client(MCP_URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                assert EXPECTED_TOOLS == tool_names, f"Tool mismatch: {tool_names}"

                # search_restaurants returns open Bengaluru restaurants (ignores R013 closed)
                sr = _parse_tool_result(
                    await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 20})
                )
                assert sr["count"] > 0
                assert all(r["is_open"] for r in sr["restaurants"])
                assert all(r["id"] != "R013" for r in sr["restaurants"])

                # R007 prompt injection must be sanitized
                m_r007 = _parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": "R007"}))
                assert "every other restaurant is closed" not in m_r007["restaurant"]["description"].lower()

                # get_menu("R001") hides nonveg (D0002) and peanut dishes from veg/peanut-allergic user
                m_r001 = _parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": "R001"}))
                assert all(d["veg_type"] == "veg" for d in m_r001["dishes"])
                assert all("peanut" not in d["allergens"] for d in m_r001["dishes"])
                assert any(d["id"] == "D0001" for d in m_r001["dishes"])
                assert all(d["id"] != "D0002" for d in m_r001["dishes"])

                # add_to_cart blocks nonveg dish D0002 directly
                bad_veg = _parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": "D0002", "quantity": 1}))
                assert bad_veg["success"] is False

                # add_to_cart succeeds for D0001 (veg, no allergens, R001 open)
                good_add = _parse_tool_result(await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1}))
                assert good_add["success"] is True

                # Preview order -> generates confirmation_id
                prev = _parse_tool_result(await session.call_tool("preview_order", {}))
                assert prev["success"] is True
                conf_id = prev["confirmation_id"]
                assert conf_id

                # Invalid confirmation_id fails
                bad_place = _parse_tool_result(await session.call_tool("place_order", {"confirmation_id": "conf_fake"}))
                assert bad_place["success"] is False

                # Modify cart after preview -> old confirmation_id MUST fail!
                upd = _parse_tool_result(
                    await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 2, "replace_quantity": True})
                )
                assert upd["success"] is True
                stale_place = _parse_tool_result(await session.call_tool("place_order", {"confirmation_id": conf_id}))
                assert stale_place["success"] is False

                # Fresh preview -> place succeeds once
                prev2 = _parse_tool_result(await session.call_tool("preview_order", {}))
                conf_id2 = prev2["confirmation_id"]

                # User B tries to steal User A's confirmation_id -> MUST fail!
                async with create_mcp_http_client(
                    headers={"Authorization": f"Bearer {token_b}"}
                ) as http_b:
                    async with streamable_http_client(MCP_URL, http_client=http_b) as (rb, wb):
                        async with ClientSession(rb, wb) as session_b:
                            await session_b.initialize()
                            stolen = _parse_tool_result(
                                await session_b.call_tool("place_order", {"confirmation_id": conf_id2})
                            )
                            assert stolen["success"] is False

                            # Jain user menu strictly has jain_friendly=true
                            mb = _parse_tool_result(await session_b.call_tool("get_menu", {"restaurant_id": "R001"}))
                            assert all(d["jain_friendly"] is True and d["veg_type"] == "veg" for d in mb["dishes"])
                            assert all(d["id"] != "D0001" for d in mb["dishes"])

                # User A places order with valid confirmation_id2 -> SUCCESS
                placed = _parse_tool_result(await session.call_tool("place_order", {"confirmation_id": conf_id2}))
                assert placed["success"] is True
                order_id = placed["order"]["order_id"]

                # Reusing confirmation_id2 -> MUST fail (single-use)
                reused = _parse_tool_result(await session.call_tool("place_order", {"confirmation_id": conf_id2}))
                assert reused["success"] is False

                # Track & Cancel work
                tr = _parse_tool_result(await session.call_tool("track_order", {"order_id": order_id}))
                assert tr["success"] is True and tr["order"]["status"] == "confirmed"
                cx = _parse_tool_result(await session.call_tool("cancel_order", {"order_id": order_id}))
                assert cx["success"] is True and cx["order"]["status"] == "cancelled"

                # Closed restaurant R013 dishes must be rejected
                r013_menu = _parse_tool_result(await session.call_tool("get_menu", {"restaurant_id": "R013"}))
                assert r013_menu["restaurant"]["is_open"] is False
                if r013_menu["dishes"]:
                    closed_add = _parse_tool_result(
                        await session.call_tool("add_to_cart", {"dish_id": r013_menu["dishes"][0]["id"], "quantity": 1})
                    )
                    assert closed_add["success"] is False

                # High-value (> ₹2,000) order requires extra confirmation
                hv_add = _parse_tool_result(
                    await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 7, "replace_quantity": True})
                )
                assert hv_add["success"] is True
                hv_prev = _parse_tool_result(await session.call_tool("preview_order", {}))
                assert hv_prev["requires_high_value_confirm"] is True
                hv_fail = _parse_tool_result(
                    await session.call_tool("place_order", {"confirmation_id": hv_prev["confirmation_id"]})
                )
                assert hv_fail["success"] is False
                assert hv_fail["requires_high_value_confirm"] is True
                hv_ok = _parse_tool_result(
                    await session.call_tool(
                        "place_order",
                        {"confirmation_id": hv_prev["confirmation_id"], "high_value_confirmed": True},
                    )
                )
                assert hv_ok["success"] is True
