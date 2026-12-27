"""Create clearly-labelled synthetic demo data for the local InvenTrack workspace.
Safe to rerun: existing DEMO-* products and seeded invoices are detected.
"""
from datetime import datetime, timedelta
from random import Random
from sqlalchemy import func
from app.db import Session, Shop, User, Product, Invoice, Line, Case, Audit

rng = Random(20261227)
db = Session()
try:
    shop = db.query(Shop).order_by(Shop.id).first()
    user = db.query(User).filter_by(shop_id=shop.id).order_by(User.id).first() if shop else None
    if not shop or not user:
        raise SystemExit("Create a local store account first, then run this seed script.")
    seeded = db.query(Product).filter(Product.shop_id == shop.id, Product.sku.like("DEMO-%")).count()
    seeded_invoices = db.query(Invoice).filter(Invoice.shop_id == shop.id).count()
    if seeded >= 12 and seeded_invoices >= 18:
        print(f"Demo data already loaded for {shop.name}: {seeded} demo products, {seeded_invoices} invoices.")
        raise SystemExit(0)

    catalog = [
        ("Wireless Earbuds", "Audio", 850, 1499, 38, 8),
        ("Bluetooth Speaker", "Audio", 1100, 1899, 24, 6),
        ("Power Bank 20K", "Power", 1250, 2199, 31, 7),
        ("USB-C Fast Charger", "Power", 420, 799, 52, 10),
        ("Smart Watch", "Wearables", 1750, 2999, 19, 5),
        ("Fitness Band", "Wearables", 900, 1599, 27, 6),
        ("Laptop Sleeve 15in", "Accessories", 350, 699, 44, 9),
        ("Wireless Mouse", "Accessories", 280, 549, 16, 7),
        ("Mechanical Keyboard", "Accessories", 1450, 2499, 22, 5),
        ("HDMI Adapter", "Accessories", 190, 399, 8, 8),
        ("Webcam 1080p", "Computer", 1350, 2299, 17, 5),
        ("Desk LED Lamp", "Home", 520, 999, 29, 6),
        ("Portable SSD 512GB", "Storage", 2600, 3899, 13, 4),
        ("Phone Stand", "Accessories", 120, 299, 6, 7),
    ]
    products = []
    for i, (name, category, cost, price, stock, reorder) in enumerate(catalog, 1):
        sku = f"DEMO-{i:03d}"
        p = db.query(Product).filter_by(shop_id=shop.id, sku=sku).first()
        if not p:
            p = Product(shop_id=shop.id, sku=sku, name=name, cost=cost*100, price=price*100,
                        stock=stock, max_stock=max(stock+20, 40), reorder_level=reorder)
            db.add(p)
            db.flush()
        products.append(p)

    existing = db.query(Invoice).filter(Invoice.shop_id == shop.id).count()
    for n in range(existing, 22):
        inv = Invoice(shop_id=shop.id, user_id=user.id,
                      created=datetime.utcnow() - timedelta(days=rng.randint(0, 27), hours=rng.randint(0, 22)))
        db.add(inv)
        db.flush()
        picks = rng.sample(products, k=rng.randint(1, 3))
        for p in picks:
            qty = rng.randint(1, min(3, max(1, p.stock)))
            discount = 0
            if n in (5, 13) and p == picks[0]:
                discount = round(p.price * qty * 0.12)
            db.add(Line(invoice_id=inv.id, product_id=p.id, qty=qty,
                        unit_price=p.price, discount=discount))
            p.stock = max(0, p.stock - qty)

    db.flush()
    # A few review examples with explicit demo evidence; these are not allegations.
    cases = [
        ("stock", products[9].id, "Demo stock count variance", 285000,
         {"expected": 12, "counted": 5, "source": "synthetic demo scenario"}),
        ("discount", db.query(Invoice).order_by(Invoice.id.desc()).offset(3).first().id,
         "Demo discount policy exception", 42000,
         {"discount_percent": 12, "policy_limit_percent": 10, "source": "synthetic demo scenario"}),
        ("excess", products[12].id, "Demo slow-moving inventory review", 156000,
         {"days_without_sale": 24, "source": "synthetic demo scenario"}),
        ("anomaly", db.query(Invoice).order_by(Invoice.id.desc()).first().id,
         "Demo unusual transaction for review", 73500,
         {"signal": "unusual basket value", "source": "synthetic demo scenario"}),
    ]
    for kind, ref, title, amount, evidence in cases:
        if not db.query(Case).filter_by(shop_id=shop.id, kind=kind, ref=ref).first():
            db.add(Case(shop_id=shop.id, kind=kind, ref=ref, title=title,
                        amount=amount, evidence=evidence, status="open"))
    db.add(Audit(shop_id=shop.id, user_id=user.id,
                 action="Loaded clearly-labelled synthetic demo products, invoices and review cases"))
    db.commit()
    print(f"Loaded demo data for {shop.name}: {len(products)} demo products, {db.query(Invoice).filter_by(shop_id=shop.id).count()} invoices, {db.query(Case).filter_by(shop_id=shop.id).count()} review cases.")
finally:
    db.close()
