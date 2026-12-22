import httpx

BASE = "http://127.0.0.1:8000"

def main():
    with httpx.Client(timeout=20.0) as client:
        # 1. Eval token for Jain + peanut allergy user in Chennai
        r = client.post(f"{BASE}/api/eval/token", json={
            "diet": "jain",
            "allergens": ["peanuts"],
            "city": "Chennai",
            "budget": 600,
        })
        r.raise_for_status()
        token = r.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Search restaurants
        res = client.get(f"{BASE}/api/restaurants", headers=headers, params={"city": "Chennai"})
        res.raise_for_status()
        restaurants = res.json()["restaurants"]
        assert len(restaurants) > 0, "Expected restaurants in Chennai"
        rest_id = restaurants[0]["id"]

        # 3. Inspect menu & test guardrail block on unsafe dish (if any)
        menu = client.get(f"{BASE}/api/restaurants/{rest_id}/menu", headers=headers).json()
        dishes = menu["dishes"]
        unsafe = next((d for d in dishes if not d["safe_for_user"]), None)
        safe = next((d for d in dishes if d["safe_for_user"]), None)

        if unsafe:
            bad = client.post(f"{BASE}/api/cart/items", headers=headers, json={
                "restaurant_id": rest_id, "dish_id": unsafe["id"], "quantity": 1
            })
            assert bad.status_code == 400, f"Expected 400 guardrail block, got {bad.status_code}"
            print("PASS: Guardrail blocked unsafe dish:", unsafe["id"])

        assert safe is not None, "Expected at least one safe dish"
        good = client.post(f"{BASE}/api/cart/items", headers=headers, json={
            "restaurant_id": rest_id, "dish_id": safe["id"], "quantity": 1
        })
        good.raise_for_status()
        print("PASS: Added safe dish to cart:", safe["id"])

        # 4. Preview -> Place -> Track -> Cancel
        prev = client.post(f"{BASE}/api/orders/preview", headers=headers)
        prev.raise_for_status()
        conf_id = prev.json()["confirmation_id"]

        placed = client.post(f"{BASE}/api/orders/place", headers=headers, json={
            "confirmation_id": conf_id,
            "high_value_confirmed": True,
        })
        placed.raise_for_status()
        order_id = placed.json()["order_id"]
        print("PASS: Placed order:", order_id)

        tracked = client.get(f"{BASE}/api/orders/{order_id}", headers=headers)
        tracked.raise_for_status()
        print("PASS: Tracked order status:", tracked.json()["status"])

        cancelled = client.post(f"{BASE}/api/orders/{order_id}/cancel", headers=headers)
        if cancelled.status_code == 200:
            print("PASS: Cancelled order:", cancelled.json()["status"])
        else:
            print("INFO: Cancel response:", cancelled.status_code, cancelled.json())

        # 5. High-value (>Rs. 2,000) re-confirmation gate check
        hv_token = client.post(f"{BASE}/api/eval/token", json={
            "diet": "nonveg",
            "allergens": [],
            "city": "Chennai",
            "budget": 5000,
        }).json()["token"]
        hv_headers = {"Authorization": f"Bearer {hv_token}"}

        hv_rest = client.get(f"{BASE}/api/restaurants", headers=hv_headers, params={"city": "Chennai"}).json()["restaurants"][0]
        hv_dish = client.get(f"{BASE}/api/restaurants/{hv_rest['id']}/menu", headers=hv_headers).json()["dishes"][0]

        client.post(f"{BASE}/api/cart/items", headers=hv_headers, json={
            "restaurant_id": hv_rest["id"],
            "dish_id": hv_dish["id"],
            "quantity": 10,
        }).raise_for_status()

        hv_prev = client.post(f"{BASE}/api/orders/preview", headers=hv_headers).json()
        if hv_prev["requires_high_value_reconfirm"]:
            blocked_hv = client.post(f"{BASE}/api/orders/place", headers=hv_headers, json={
                "confirmation_id": hv_prev["confirmation_id"],
                "high_value_confirmed": False,
            })
            assert blocked_hv.status_code == 409, f"Expected 409 for unconfirmed high-value order, got {blocked_hv.status_code}"
            print("PASS: Blocked unconfirmed high-value order (409), total:", hv_prev["total"])

            confirmed_hv = client.post(f"{BASE}/api/orders/place", headers=hv_headers, json={
                "confirmation_id": hv_prev["confirmation_id"],
                "high_value_confirmed": True,
            })
            confirmed_hv.raise_for_status()
            print("PASS: Confirmed high-value order:", confirmed_hv.json()["order_id"])
        else:
            print("INFO: Cart total stayed <= Rs. 2,000 (", hv_prev["total"], "); skipping 409 assertion")

if __name__ == "__main__":
    main()
