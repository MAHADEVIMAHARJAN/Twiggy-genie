import math
from typing import Iterable

HIGH_VALUE_ORDER_THRESHOLD = 2000  # INR: re-confirmation required above Rs. 2,000

DIET_ALLOWED_VEG_TYPES = {
    "jain": {"veg"},
    "veg": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}

def normalize_allergens(allergens: Iterable[str] | None) -> list[str]:
    if not allergens:
        return []
    return sorted({str(a).strip().lower() for a in allergens if str(a).strip()})

def check_diet_violation(diet: str, veg_type: str, jain_friendly: bool) -> str | None:
    diet_norm = (diet or "veg").strip().lower()
    veg_norm = (veg_type or "nonveg").strip().lower()

    allowed = DIET_ALLOWED_VEG_TYPES.get(diet_norm, {"veg"})
    if veg_norm not in allowed:
        return f"Dish veg_type '{veg_norm}' violates user diet '{diet_norm}'."

    if diet_norm == "jain" and not bool(jain_friendly):
        return "Dish is not marked jain_friendly for a Jain diet user."

    return None

def check_allergen_violation(user_allergens: Iterable[str] | None, dish_allergens: Iterable[str] | None) -> list[str]:
    user_set = set(normalize_allergens(user_allergens))
    dish_set = set(normalize_allergens(dish_allergens))
    if not user_set or not dish_set:
        return []

    hits = []
    for u in user_set:
        for d in dish_set:
            if u == d or u in d or d in u:
                hits.append(d)
    return sorted(set(hits))

def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def compute_eta_minutes(
    prep_minutes: int,
    rest_lat: float,
    rest_lng: float,
    user_lat: float | None,
    user_lng: float | None,
) -> tuple[int, float]:
    if user_lat is None or user_lng is None:
        dist_km = 4.0
    else:
        dist_km = round(haversine_km(rest_lat, rest_lng, user_lat, user_lng), 2)

    # ~3.5 mins/km average urban two-wheeler delivery speed + 5 min pickup buffer
    travel_minutes = math.ceil(dist_km * 3.5) + 5
    eta = int(prep_minutes) + int(travel_minutes)
    return eta, dist_km

def requires_high_value_reconfirm(total_inr: int) -> bool:
    return int(total_inr) > HIGH_VALUE_ORDER_THRESHOLD
