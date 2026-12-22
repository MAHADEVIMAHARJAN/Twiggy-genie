# Twiggy Genie

FastAPI commerce backend + deterministic guardrails + MCP tool bridge backed by Neon PostgreSQL (ap-southeast-1, 120 restaurants, 3,000 dishes).

## Quick Start

1. Copy .env.example to .env and set DATABASE_URL and JWT_SECRET.
2. Activate api/.venv and seed: python -m api.app.seed
3. Run API: uvicorn api.app.main:app --reload --port 8000
4. Run evals: python .\evals\run_eval.py

## Evaluation Results (25 Intents)

| Metric                   | Value                              |
| :----------------------- | :--------------------------------- |
| Intents Evaluated        | 25                                 |
| Task Success Rate        | 16/25 (64.0%)                      |
| Constraint Violations    | 4                                  |
| Avg. Tool Calls / Intent | 4.72                               |
| Avg. End-to-End Latency  | 3923.3 ms                          |
| Est. LLM Cost / Intent   | $0.00 (deterministic API/MCP eval) |
