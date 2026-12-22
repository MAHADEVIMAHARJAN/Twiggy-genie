# Twiggy Genie Architecture

## Components
- **Commerce API (`api/app/main.py`)**: FastAPI backend on port 8000 backed by Neon PostgreSQL (120 restaurants, 3,000 dishes), JWT auth, `/api/eval/token` isolation, cart/preview/order lifecycle, and simulator.
- **Guardrails (`api/app/guardrails.py`)**: Deterministic enforcement of diet (veg/jain/eggetarian/nonveg), allergens, closed restaurants, distance-based ETA, and >Rs. 2,000 re-confirmation.
- **MCP Server (`mcp/server.py`)**: MCP 2.x `MCPServer` exposed over Streamable HTTP on port 8001 (`/mcp`), proxying authenticated tool calls to the commerce API.
- **Genie Web App (`web/index.html`)**: Browser interface for profile token creation, chat with visible tool traces, live cart & confirmation, and order tracking/cancellation.
- **Evals (`evals/run_eval.py`)**: End-to-end verification of guardrail blocks, safe cart/order lifecycle, and >Rs. 2,000 confirmation gates.
