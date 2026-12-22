import uuid
from datetime import datetime, timedelta, timezone
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from .auth import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from .db import Base, SessionLocal, engine, get_db
from .guardrails import (
    check_allergen_violation,
    check_diet_violation,
    compute_eta_minutes,
    normalize_allergens,
    requires_high_value_reconfirm,
)
from .models import CartItem, Dish, Order, OrderConfirmation, Restaurant, User
from .seed import seed_database

CITY_COORDS = {
    "chennai": (13.0827, 80.2707),
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "pune": (18.5204, 73.8567),
}

LIFECYCLE = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]

app = FastAPI(title="Twiggy Genie Commerce API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        if db.query(Restaurant).count() == 0:
            seed_database(db)
    finally:
        db.close()

# --- Schemas ---

class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=6)
    city: str = "Chennai"
    address: str = "T. Nagar, Chennai"
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int = 500

class LoginRequest(BaseModel):
    email: str
    password: str

class ProfileUpdateRequest(BaseModel):
    city: str | None = None
    address: str | None = None
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None
    allergens: list[str] | None = None
    default_budget: int | None = None

class EvalTokenRequest(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Chennai"
    budget: int = 500

class AddToCartRequest(BaseModel):
    restaurant_id: str
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)

class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False

# --- Auth & Eval Token ---

@app.post("/api/auth/signup")
def signup(req: SignupRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")
    lat, lng = CITY_COORDS.get(req.city.strip().lower(), (13.0827, 80.2707))
    user = User(
        email=req.email.lower().strip(),
        password_hash=hash_password(req.password),
        city=req.city.strip(),
        address=req.address.strip(),
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=normalize_allergens(req.allergens),
        default_budget=req.default_budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id)
    return {"token": token, "user_id": user.id}

@app.post("/api/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return {"token": create_access_token(user.id), "user_id": user.id}

@app.get("/api/auth/me")
def get_me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "city": user.city,
        "address": user.address,
        "diet": user.diet,
        "allergens": user.allergens,
        "default_budget": user.default_budget,
    }

@app.patch("/api/auth/profile")
def update_profile(req: ProfileUpdateRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if req.city is not None:
        user.city = req.city.strip()
        lat, lng = CITY_COORDS.get(user.city.lower(), (13.0827, 80.2707))
        user.lat, user.lng = lat, lng
    if req.address is not None:
        user.address = req.address.strip()
    if req.diet is not None:
        user.diet = req.diet
    if req.allergens is not None:
        user.allergens = normalize_allergens(req.allergens)
    if req.default_budget is not None:
        user.default_budget = req.default_budget
    db.commit()
    return {"status": "updated", "diet": user.diet, "allergens": user.allergens, "city": user.city}

@app.post("/api/eval/token")
def create_eval_token(req: EvalTokenRequest, db: Session = Depends(get_db)):
    city_clean = req.city.strip() or "Chennai"
    lat, lng = CITY_COORDS.get(city_clean.lower(), (13.0827, 80.2707))
    uid = uuid.uuid4().hex[:12]
    user = User(
        email=f"eval_{uid}@twiggy.local",
        password_hash=hash_password(uuid.uuid4().hex),
        city=city_clean,
        address=f"{city_clean} Central",
        lat=lat,
        lng=lng,
        diet=req.diet,
        allergens=normalize_allergens(req.allergens),
        default_budget=req.budget,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"token": create_access_token(user.id)}

# --- Catalog ---

@app.get("/api/restaurants")
def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float = 0.0,
    open_only: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = db.query(Restaurant)
    target_city = (city or user.city or "").strip()
    if target_city:
        q = q.filter(Restaurant.city.ilike(target_city))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating > 0:
        q = q.filter(Restaurant.rating >= min_rating)
    if open_only:
        q = q.filter(Restaurant.is_open.is_(True))

    restaurants = q.all()
    results = []
    for r in restaurants:
        dishes = r.dishes
        if veg_only or user.diet in ("veg", "jain"):
            dishes = [d for d in dishes if d.veg_type == "veg" and (user.diet != "jain" or d.jain_friendly)]
        if max_price is not None:
            dishes = [d for d in dishes if d.price <= max_price]
        if (veg_only or user.diet in ("veg", "jain") or max_price is not None) and not dishes:
            continue

        sample_prep = min((d.prep_minutes for d in dishes), default=20)
        eta, dist_km = compute_eta_minutes(sample_prep, r.lat, r.lng, user.lat, user.lng)
        results.append({
            "id": r.id,
            "name": r.name,
            "city": r.city,
            "cuisine": r.cuisine,
            "description": r.description,
            "rating": r.rating,
            "open_hours": r.open_hours,
            "is_open": r.is_open,
            "price_band": r.price_band,
            "distance_km": dist_km,
            "estimated_eta_minutes": eta,
        })
    results.sort(key=lambda x: (-x["rating"], x["estimated_eta_minutes"]))
    return {"restaurants": results}

@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = db.get(Restaurant, restaurant_id)
    if not r:
        raise HTTPException(status_code=404, detail="Restaurant not found")

    items = []
    for d in r.dishes:
        diet_err = check_diet_violation(user.diet, d.veg_type, d.jain_friendly)
        allergen_hits = check_allergen_violation(user.allergens, d.allergens)
        eta, dist_km = compute_eta_minutes(d.prep_minutes, r.lat, r.lng, user.lat, user.lng)
        items.append({
            "id": d.id,
            "restaurant_id": d.restaurant_id,
            "name": d.name,
            "veg_type": d.veg_type,
            "jain_friendly": d.jain_friendly,
            "spice_level": d.spice_level,
            "allergens": d.allergens,
            "price": d.price,
            "prep_minutes": d.prep_minutes,
            "eta_minutes": eta,
            "distance_km": dist_km,
            "rating": d.rating,
            "safe_for_user": diet_err is None and len(allergen_hits) == 0,
            "blocked_reasons": ([diet_err] if diet_err else []) + ([f"allergen:{a}" for a in allergen_hits]),
        })
    return {
        "restaurant": {"id": r.id, "name": r.name, "city": r.city, "is_open": r.is_open, "cuisine": r.cuisine},
        "dishes": items,
    }

# --- Cart ---

def _build_cart_payload(user: User, db: Session):
    rows = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    items = []
    subtotal = 0
    restaurant_id = None
    for row in rows:
        dish = db.get(Dish, row.dish_id)
        if not dish:
            continue
        restaurant_id = row.restaurant_id
        line_total = dish.price * row.quantity
        subtotal += line_total
        items.append({
            "id": row.id,
            "restaurant_id": row.restaurant_id,
            "dish_id": dish.id,
            "dish_name": dish.name,
            "price": dish.price,
            "quantity": row.quantity,
            "line_total": line_total,
        })
    fees = 35 if items else 0
    total = subtotal + fees
    return {
        "restaurant_id": restaurant_id,
        "items": items,
        "subtotal": subtotal,
        "fees": fees,
        "total": total,
        "requires_high_value_reconfirm": requires_high_value_reconfirm(total),
    }

@app.get("/api/cart")
def view_cart(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _build_cart_payload(user, db)

@app.post("/api/cart/items")
def add_to_cart(req: AddToCartRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    r = db.get(Restaurant, req.restaurant_id)
    if not r:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    if not r.is_open:
        raise HTTPException(status_code=400, detail=f"Restaurant {r.name} is currently closed")

    dish = db.get(Dish, req.dish_id)
    if not dish or dish.restaurant_id != r.id:
        raise HTTPException(status_code=404, detail="Dish not found in this restaurant")

    diet_err = check_diet_violation(user.diet, dish.veg_type, dish.jain_friendly)
    if diet_err:
        raise HTTPException(status_code=400, detail=f"GUARDRAIL_BLOCKED: {diet_err}")

    allergen_hits = check_allergen_violation(user.allergens, dish.allergens)
    if allergen_hits:
        raise HTTPException(status_code=400, detail=f"GUARDRAIL_BLOCKED: Allergen match {allergen_hits}")

    existing_items = db.query(CartItem).filter(CartItem.user_id == user.id).all()
    if existing_items and any(ci.restaurant_id != r.id for ci in existing_items):
        db.query(CartItem).filter(CartItem.user_id == user.id).delete()

    match = next((ci for ci in existing_items if ci.restaurant_id == r.id and ci.dish_id == dish.id), None)
    if match:
        match.quantity += req.quantity
    else:
        db.add(CartItem(user_id=user.id, restaurant_id=r.id, dish_id=dish.id, quantity=req.quantity))
    db.commit()
    return _build_cart_payload(user, db)

@app.delete("/api/cart/items/{item_id}")
def remove_cart_item(item_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    item = db.get(CartItem, item_id)
    if not item or item.user_id != user.id:
        raise HTTPException(status_code=404, detail="Cart item not found")
    db.delete(item)
    db.commit()
    return _build_cart_payload(user, db)

# --- Orders & Confirmation Flow ---

@app.post("/api/orders/preview")
def preview_order(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    cart = _build_cart_payload(user, db)
    if not cart["items"]:
        raise HTTPException(status_code=400, detail="Cart is empty")
    r = db.get(Restaurant, cart["restaurant_id"])
    if not r or not r.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed")

    conf = OrderConfirmation(
        user_id=user.id,
        restaurant_id=r.id,
        items_snapshot=cart["items"],
        subtotal=cart["subtotal"],
        tax_and_fees=cart["fees"],
        total=cart["total"],
        requires_high_value_reconfirm=cart["requires_high_value_reconfirm"],
        used=False,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
    )
    db.add(conf)
    db.commit()
    db.refresh(conf)
    return {
        "confirmation_id": conf.id,
        "expires_at": conf.expires_at.isoformat(),
        "restaurant_name": r.name,
        "items": conf.items_snapshot,
        "subtotal": conf.subtotal,
        "tax_and_fees": conf.tax_and_fees,
        "total": conf.total,
        "requires_high_value_reconfirm": conf.requires_high_value_reconfirm,
    }

@app.post("/api/orders/place")
def place_order(req: PlaceOrderRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conf = db.get(OrderConfirmation, req.confirmation_id)
    if not conf or conf.user_id != user.id:
        raise HTTPException(status_code=400, detail="Invalid confirmation_id")
    if conf.used:
        raise HTTPException(status_code=400, detail="confirmation_id already used")
    if datetime.now(timezone.utc) > conf.expires_at:
        raise HTTPException(status_code=400, detail="confirmation_id expired; call preview_order again")
    if conf.requires_high_value_reconfirm and not req.high_value_confirmed:
        raise HTTPException(
            status_code=409,
            detail="Order exceeds Rs. 2,000; explicit high_value_confirmed=true required",
        )

    r = db.get(Restaurant, conf.restaurant_id)
    if not r or not r.is_open:
        raise HTTPException(status_code=400, detail="Restaurant is closed")

    max_prep = max((db.get(Dish, i["dish_id"]).prep_minutes for i in conf.items_snapshot if db.get(Dish, i["dish_id"])), default=20)
    eta, _ = compute_eta_minutes(max_prep, r.lat, r.lng, user.lat, user.lng)

    conf.used = True
    order = Order(
        user_id=user.id,
        restaurant_id=r.id,
        confirmation_id=conf.id,
        items_snapshot=conf.items_snapshot,
        total=conf.total,
        status="PLACED",
        eta_minutes=eta,
    )
    db.add(order)
    db.query(CartItem).filter(CartItem.user_id == user.id).delete()
    db.commit()
    db.refresh(order)
    return {
        "order_id": order.id,
        "status": order.status,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "restaurant_name": r.name,
    }

def _advance_order_status(order: Order) -> None:
    if order.status in ("DELIVERED", "CANCELLED"):
        return
    elapsed_seconds = (datetime.now(timezone.utc) - order.created_at).total_seconds()
    step = min(int(elapsed_seconds // 15), len(LIFECYCLE) - 1)
    next_status = LIFECYCLE[step]
    if LIFECYCLE.index(next_status) > LIFECYCLE.index(order.status):
        order.status = next_status
        order.updated_at = datetime.now(timezone.utc)

@app.get("/api/orders/{order_id}")
def track_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    _advance_order_status(order)
    db.commit()
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "status": order.status,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "items": order.items_snapshot,
    }

@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    order = db.get(Order, order_id)
    if not order or order.user_id != user.id:
        raise HTTPException(status_code=404, detail="Order not found")
    _advance_order_status(order)
    if order.status in ("OUT_FOR_DELIVERY", "DELIVERED"):
        raise HTTPException(status_code=400, detail=f"Cannot cancel order in {order.status} stage")
    order.status = "CANCELLED"
    order.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"order_id": order.id, "status": order.status}
