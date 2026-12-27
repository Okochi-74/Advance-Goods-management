"""Schema. Money is stored as integer paise so calculations are exact."""
import os
from datetime import datetime, timezone
from sqlalchemy import (JSON, CheckConstraint as Check, Column as C, DateTime, ForeignKey as FK,
                        Integer as I, String as S, UniqueConstraint as U, create_engine, inspect, text)
from sqlalchemy.orm import declarative_base, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///./inventrack.db").replace("postgresql://", "postgresql+psycopg://")
engine = create_engine(url, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)
Base = declarative_base()
now = lambda: datetime.now(timezone.utc)
shop_fk = lambda: C(FK("shops.id"), nullable=False, index=True)

class Shop(Base):
    __tablename__ = "shops"
    id = C(I, primary_key=True); name = C(S(120), nullable=False)
    max_discount_pct = C(I, nullable=False, default=10)
    gst_pct = C(I, nullable=False, default=5, server_default="5")

class User(Base):
    __tablename__ = "users"
    id = C(I, primary_key=True); shop_id = shop_fk()
    email = C(S(200), unique=True, nullable=False); password = C(S(200), nullable=False)
    role = C(S(10), nullable=False)

class Product(Base):
    __tablename__ = "products"
    id = C(I, primary_key=True); shop_id = shop_fk()
    sku = C(S(40), nullable=False); name = C(S(120), nullable=False)
    cost = C(I, nullable=False); price = C(I, nullable=False)
    stock = C(I, nullable=False); max_stock = C(I, nullable=False)
    reorder_level = C(I, nullable=False, default=5)
    __table_args__ = (U("shop_id", "sku"), Check("cost >= 0 AND price >= 0 AND stock >= 0"))

class Invoice(Base):
    __tablename__ = "invoices"
    id = C(I, primary_key=True); shop_id = shop_fk()
    user_id = C(FK("users.id"), nullable=False); created = C(DateTime, default=now)
    gst_pct = C(I, nullable=False, default=5, server_default="5")  # rate at the time of sale

class Line(Base):
    __tablename__ = "invoice_lines"
    id = C(I, primary_key=True); invoice_id = C(FK("invoices.id"), nullable=False, index=True)
    product_id = C(FK("products.id"), nullable=False)
    qty = C(I, nullable=False); unit_price = C(I, nullable=False); discount = C(I, nullable=False)
    __table_args__ = (Check("qty > 0 AND discount >= 0 AND discount <= qty * unit_price"),)

class Case(Base):
    __tablename__ = "cases"
    id = C(I, primary_key=True); shop_id = shop_fk()
    kind = C(S(12), nullable=False); ref = C(I, nullable=False)
    title = C(S(200), nullable=False); amount = C(I, nullable=False)
    evidence = C(JSON, nullable=False); status = C(S(12), nullable=False, default="open")
    note = C(S(500), default=""); created = C(DateTime, default=now)
    __table_args__ = (U("shop_id", "kind", "ref"),)

class Audit(Base):
    __tablename__ = "audit_log"
    id = C(I, primary_key=True); shop_id = shop_fk()
    user_id = C(FK("users.id"), nullable=False); action = C(S(200), nullable=False)
    at = C(DateTime, default=now)

def migrate():
    """create_all never alters existing tables, so add newer columns here."""
    for table in ("shops", "invoices"):
        if "gst_pct" not in {c["name"] for c in inspect(engine).get_columns(table)}:
            with engine.begin() as con:
                con.execute(text(f"ALTER TABLE {table} ADD COLUMN gst_pct INTEGER NOT NULL DEFAULT 5"))
