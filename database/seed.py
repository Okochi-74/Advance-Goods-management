"""Demo data reproducing the deck's scenario. Usage: DEMO_PASSWORD=... python database/seed.py"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from app.db import Invoice, Line, Product, Session, User
from app.main import Register, count, register
from app import engine

with Session() as db:
    register(Register(email="owner@demo.example", password=os.environ["DEMO_PASSWORD"], shop="Demo Store"), db)
    u = db.query(User).filter_by(email="owner@demo.example").one()
    mk = lambda sku, name, stock, mx: Product(shop_id=u.shop_id, sku=sku, name=name, cost=50000,
                                              price=100000, stock=stock, max_stock=mx)
    sold, missing, excess = mk("A1", "Mixer jar", 100, 200), mk("B2", "Steel flask", 50, 60), mk("C3", "Lamp", 45, 20)
    db.add_all([sold, missing, excess]); db.commit()
    for _ in range(20):  # limit is 10% (Rs 100); each discount is Rs 200
        inv = Invoice(shop_id=u.shop_id, user_id=u.id); db.add(inv); db.flush()
        db.add(Line(invoice_id=inv.id, product_id=sold.id, qty=1, unit_price=100000, discount=20000))
    db.commit()
    count(missing.id, 40, u, db)
    engine.scan(db, u.shop_id)
print("Seeded owner@demo.example")
