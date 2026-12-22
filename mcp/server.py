import os
from typing import Any
import httpx
from mcp.server.mcpserver import MCPServer
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse
from starlette.routing import Mount
import uvicorn

API_BASE_URL = os.getenv("TWIGGY_API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")

mcp = MCPServer("twiggy-genie-mcp")


def _extract_token(explicit_token: str | None = None) -> str:
    if explicit_token:
        return explicit_token.removeprefix("Bearer ").strip()
    raise ValueError("Missing Bearer token. Pass token or Authorization: Bearer <token> header.")


async def _call_api(
    method: str,
    path: str,
    token: str,
    params: dict | None = None,
    json_body: dict | None = None,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {_extract_token(token)}"}
    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.request(
            method=method,
            url=f"{API_BASE_URL}{path}",
            headers=headers,
            params=params,
            json=json_body,
        )
        try:
            payload = resp.json()
        except Exception:
            payload = {"raw": resp.text}
        if resp.status_code >= 400:
            return {"error": True, "status_code": resp.status_code, "detail": payload}
        return payload


@mcp.tool()
async def search_restaurants(
    token: str,
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float = 0.0,
    open_only: bool = False,
) -> dict[str, Any]:
    """Search restaurants matching city, cuisine, diet, price, rating, and open status."""
    params: dict[str, Any] = {
        "veg_only": veg_only,
        "min_rating": min_rating,
        "open_only": open_only,
    }
    if city:
        params["city"] = city
    if cuisine:
        params["cuisine"] = cuisine
    if max_price is not None:
        params["max_price"] = max_price
    return await _call_api("GET", "/api/restaurants", token, params=params)


@mcp.tool()
async def get_menu(token: str, restaurant_id: str) -> dict[str, Any]:
    """Fetch dishes for a restaurant with deterministic diet/allergen safety flags and ETA."""
    return await _call_api("GET", f"/api/restaurants/{restaurant_id}/menu", token)


@mcp.tool()
async def add_to_cart(token: str, restaurant_id: str, dish_id: str, quantity: int = 1) -> dict[str, Any]:
    """Add a dish to the user's cart after enforcing diet, allergen, and open-restaurant guardrails."""
    return await _call_api(
        "POST",
        "/api/cart/items",
        token,
        json_body={"restaurant_id": restaurant_id, "dish_id": dish_id, "quantity": quantity},
    )


@mcp.tool()
async def view_cart(token: str) -> dict[str, Any]:
    """View current cart items, subtotal, fees, total, and high-value confirmation flag."""
    return await _call_api("GET", "/api/cart", token)


@mcp.tool()
async def preview_order(token: str) -> dict[str, Any]:
    """Create an expiring confirmation_id snapshot before placing an order."""
    return await _call_api("POST", "/api/orders/preview", token)


@mcp.tool()
async def place_order(token: str, confirmation_id: str, high_value_confirmed: bool = False) -> dict[str, Any]:
    """Place an order using a valid confirmation_id (requires high_value_confirmed=true above Rs. 2,000)."""
    return await _call_api(
        "POST",
        "/api/orders/place",
        token,
        json_body={"confirmation_id": confirmation_id, "high_value_confirmed": high_value_confirmed},
    )


@mcp.tool()
async def track_order(token: str, order_id: str) -> dict[str, Any]:
    """Track live order status and ETA."""
    return await _call_api("GET", f"/api/orders/{order_id}", token)


@mcp.tool()
async def cancel_order(token: str, order_id: str) -> dict[str, Any]:
    """Cancel an order before it reaches OUT_FOR_DELIVERY."""
    return await _call_api("POST", f"/api/orders/{order_id}/cancel", token)


if __name__ == "__main__":
    mcp_app = mcp.streamable_http_app()
    uvicorn.run(mcp_app, host="0.0.0.0", port=8001)
