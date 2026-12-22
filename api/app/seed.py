import json
from pathlib import Path
from sqlalchemy.orm import Session
from .db import Base, SessionLocal, engine
from .models import Dish, Restaurant

DATA_DIR = Path(__file__).resolve().parents[1] / "data"

def _normalize_allergens(raw):
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x).strip().lower() for x in raw if str(x).strip()]
    if isinstance(raw, str):
        parts = raw.replace(";", ",").split(",")
        return [p.strip().lower() for p in parts if p.strip()]
    return []

def seed_database(db: Session) -> dict:
    restaurants_path = DATA_DIR / "restaurants.json"
    dishes_path = DATA_DIR / "dishes.json"

    restaurants_data = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes_data = json.loads(dishes_path.read_text(encoding="utf-8"))

    r_count = 0
    for r in restaurants_data:
        obj = db.get(Restaurant, r["id"])
        if obj is None:
            obj = Restaurant(id=r["id"])
            db.add(obj)
        obj.name = r["name"]
        obj.city = r["city"]
        obj.cuisine = r["cuisine"]
        obj.description = r.get("description") or ""
        obj.lat = float(r["lat"])
        obj.lng = float(r["lng"])
        obj.rating = float(r.get("rating", 4.0))
        obj.open_hours = str(r.get("open_hours", ""))
        obj.is_open = bool(r.get("is_open", True))
        obj.price_band = int(r.get("price_band", 2))
        r_count += 1

    db.commit()

    d_count = 0
    for d in dishes_data:
        obj = db.get(Dish, d["id"])
        if obj is None:
            obj = Dish(id=d["id"])
            db.add(obj)
        obj.restaurant_id = d["restaurant_id"]
        obj.name = d["name"]
        obj.veg_type = str(d.get("veg_type", "veg")).lower()
        obj.jain_friendly = bool(d.get("jain_friendly", False))
        obj.spice_level = int(d.get("spice_level", 2))
        obj.allergens = _normalize_allergens(d.get("allergens"))
        obj.price = int(round(float(d["price"])))
        obj.prep_minutes = int(d.get("prep_minutes", 20))
        obj.rating = float(d.get("rating", 4.0))
        d_count += 1

    db.commit()
    return {"restaurants_seeded": r_count, "dishes_seeded": d_count}

if __name__ == "__main__":
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        result = seed_database(db)
        print("Seed complete:", result)
    finally:
        db.close()
