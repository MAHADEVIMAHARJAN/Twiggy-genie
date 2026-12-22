import argparse
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "http://127.0.0.1:8000"
INTENTS_PATH = Path("api/data/intents.json")


def api_call(method: str, path: str, token: str | None = None, payload: dict | None = None):
    url = f"{BASE_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, body, (time.perf_counter() - t0) * 1000
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            body = json.loads(raw)
        except Exception:
            body = {"detail": raw}
        return e.code, body, (time.perf_counter() - t0) * 1000


def run_intent(intent: dict) -> dict:
    profile = intent.get("profile", {})
    expect = intent.get("expect", {})
    diet = profile.get("diet", "veg")
    allergens = profile.get("allergens", [])
    city = profile.get("city", "Bengaluru")
    max_total = expect.get("max_total")

    tool_calls = 0
    total_ms = 0.0
    violations = 0

    # 1. Create isolated profile token
    status, tok_data, ms = api_call(
        "POST",
        "/api/eval/token",
        payload={
            "city": city,
            "diet": diet,
            "allergens": allergens,
            "budget": max_total or 1000,
        },
    )
    tool_calls += 1
    total_ms += ms
    token = tok_data.get("access_token") or tok_data.get("token") or tok_data.get("jwt")
    if status != 200 or not token:
        return {"id": intent["id"], "ok": False, "violations": 1, "calls": tool_calls, "ms": total_ms, "reason": f"token:{status}"}

    # 2. Search restaurants
    params = {"city": city, "open_only": "true"}
    if diet in ("veg", "jain"):
        params["veg_only"] = "true"
    if max_total:
        params["max_price"] = str(max_total)
    qs = urllib.parse.urlencode(params)
    status, r_data, ms = api_call("GET", f"/api/restaurants?{qs}", token=token)
    tool_calls += 1
    total_ms += ms
    restaurants = r_data if isinstance(r_data, list) else r_data.get("restaurants", r_data.get("items", []))
    if status != 200 or not restaurants:
        return {"id": intent["id"], "ok": False, "violations": 0, "calls": tool_calls, "ms": total_ms, "reason": "no_restaurants"}

    # 3. Pick first restaurant with at least one safe dish
    chosen_rest = None
    chosen_dish = None
    for rest in restaurants[:5]:
        rid = rest.get("id") or rest.get("restaurant_id")
        if not rid:
            continue
        status, m_data, ms = api_call("GET", f"/api/restaurants/{rid}/menu", token=token)
        tool_calls += 1
        total_ms += ms
        if status != 200:
            continue
        dishes = m_data.get("safe_dishes", m_data.get("dishes", m_data.get("items", [])))
        if max_total:
            under_budget = [d for d in dishes if (d.get("price") or 99999) <= max_total]
            if under_budget:
                chosen_rest, chosen_dish = rid, under_budget[0]
                break
        elif dishes:
            chosen_rest, chosen_dish = rid, dishes[0]
            break

    if not chosen_dish:
        return {"id": intent["id"], "ok": False, "violations": 0, "calls": tool_calls, "ms": total_ms, "reason": "no_safe_dish"}

    # Verify allergen constraint if returned by API
    no_allergen = expect.get("no_allergen")
    dish_allergens = [a.lower() for a in chosen_dish.get("allergens", [])]
    if no_allergen and no_allergen.lower() in dish_allergens:
        violations += 1

    # 4. Add safe dish to cart
    did = chosen_dish.get("id") or chosen_dish.get("dish_id")
    status, _, ms = api_call(
        "POST",
        "/api/cart/items",
        token=token,
        payload={"restaurant_id": chosen_rest, "dish_id": did, "quantity": 1},
    )
    tool_calls += 1
    total_ms += ms
    if status != 200:
        return {"id": intent["id"], "ok": False, "violations": violations, "calls": tool_calls, "ms": total_ms, "reason": f"cart:{status}"}

    # 5. Preview order (confirms before order)
    status, p_data, ms = api_call("POST", "/api/orders/preview", token=token)
    tool_calls += 1
    total_ms += ms
    if status != 200 or not p_data.get("confirmation_id"):
        return {"id": intent["id"], "ok": False, "violations": violations, "calls": tool_calls, "ms": total_ms, "reason": f"preview:{status}"}

    total = p_data.get("total", p_data.get("grand_total", 0))
    if max_total and total > max_total:
        violations += 1

    ok = violations == 0
    return {"id": intent["id"], "ok": ok, "violations": violations, "calls": tool_calls, "ms": total_ms, "reason": "ok" if ok else "constraint"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=25, help="Number of intents to run (default: 25)")
    args = parser.parse_args()

    intents = json.loads(INTENTS_PATH.read_text(encoding="utf-8"))[: args.limit]
    results = [run_intent(i) for i in intents]

    passed = sum(1 for r in results if r["ok"])
    total = len(results)
    violations = sum(r["violations"] for r in results)
    avg_calls = sum(r["calls"] for r in results) / total if total else 0
    avg_ms = sum(r["ms"] for r in results) / total if total else 0

    print("\n### Evaluation Summary (Copy into README.md)\n")
    print("| Metric | Value |")
    print("| :--- | :--- |")
    print(f"| Intents Evaluated | {total} |")
    print(f"| Task Success Rate | {passed}/{total} ({(passed / total * 100):.1f}%) |")
    print(f"| Constraint Violations | {violations} |")
    print(f"| Avg. Tool Calls / Intent | {avg_calls:.2f} |")
    print(f"| Avg. End-to-End Latency | {avg_ms:.1f} ms |")
    print("| Est. LLM Cost / Intent | $0.00 (deterministic API/MCP eval) |\n")

    failures = [r for r in results if not r["ok"]]
    if failures:
        print("Failures:")
        for f in failures:
            print(f"  - Intent #{f['id']}: {f['reason']} (violations={f['violations']})")


if __name__ == "__main__":
    main()
