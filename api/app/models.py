import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String, Text
)
from sqlalchemy.orm import relationship
from .db import Base

def utcnow():
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    email = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    city = Column(String, nullable=False, default="Chennai")
    address = Column(String, nullable=False, default="")
    lat = Column(Float, nullable=True)
    lng = Column(Float, nullable=True)
    diet = Column(String, nullable=False, default="veg")  # veg | jain | eggetarian | nonveg
    allergens = Column(JSON, nullable=False, default=list)
    default_budget = Column(Integer, nullable=False, default=500)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    cart_items = relationship("CartItem", back_populates="user", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="user", cascade="all, delete-orphan")

class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(String, primary_key=True)  # R001..R120
    name = Column(String, nullable=False)
    city = Column(String, index=True, nullable=False)
    cuisine = Column(String, index=True, nullable=False)
    description = Column(Text, nullable=False, default="")
    lat = Column(Float, nullable=False)
    lng = Column(Float, nullable=False)
    rating = Column(Float, nullable=False, default=4.0)
    open_hours = Column(String, nullable=False, default="")
    is_open = Column(Boolean, nullable=False, default=True)
    price_band = Column(Integer, nullable=False, default=2)

    dishes = relationship("Dish", back_populates="restaurant", cascade="all, delete-orphan")

class Dish(Base):
    __tablename__ = "dishes"

    id = Column(String, primary_key=True)  # D0001..D3000
    restaurant_id = Column(String, ForeignKey("restaurants.id"), index=True, nullable=False)
    name = Column(String, nullable=False)
    veg_type = Column(String, index=True, nullable=False)  # veg | egg | nonveg
    jain_friendly = Column(Boolean, nullable=False, default=False)
    spice_level = Column(Integer, nullable=False, default=2)
    allergens = Column(JSON, nullable=False, default=list)
    price = Column(Integer, nullable=False)
    prep_minutes = Column(Integer, nullable=False, default=20)
    rating = Column(Float, nullable=False, default=4.0)

    restaurant = relationship("Restaurant", back_populates="dishes")

class CartItem(Base):
    __tablename__ = "cart_items"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    dish_id = Column(String, ForeignKey("dishes.id"), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="cart_items")

class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"

    id = Column(String, primary_key=True, default=lambda: f"conf_{uuid.uuid4().hex[:12]}")
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, nullable=False)
    items_snapshot = Column(JSON, nullable=False)
    subtotal = Column(Integer, nullable=False)
    tax_and_fees = Column(Integer, nullable=False)
    total = Column(Integer, nullable=False)
    requires_high_value_reconfirm = Column(Boolean, nullable=False, default=False)
    used = Column(Boolean, nullable=False, default=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow)

class Order(Base):
    __tablename__ = "orders"

    id = Column(String, primary_key=True, default=lambda: f"ord_{uuid.uuid4().hex[:10]}")
    user_id = Column(String, ForeignKey("users.id"), index=True, nullable=False)
    restaurant_id = Column(String, ForeignKey("restaurants.id"), nullable=False)
    confirmation_id = Column(String, nullable=False)
    items_snapshot = Column(JSON, nullable=False)
    total = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="PLACED")  # PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED | CANCELLED
    eta_minutes = Column(Integer, nullable=False, default=30)
    created_at = Column(DateTime(timezone=True), default=utcnow)
    updated_at = Column(DateTime(timezone=True), default=utcnow)

    user = relationship("User", back_populates="orders")
