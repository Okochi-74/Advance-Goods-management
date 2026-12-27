import csv, hashlib, hmac, io, logging, os, secrets, time
from datetime import timezone
from pathlib import Path
import jwt
from fastapi import Body, Depends, FastAPI, Header, HTTPException, Response, UploadFile, File
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, PrivateAttr, model_validator
from sqlalchemy import func, update
from sqlalchemy.exc import IntegrityError
from . import engine as intel
from .db import Audit, Base, Case, Invoice, Line, Product, Session, Shop, User, engine, migrate

logging.basicConfig(level=logging.INFO)
SECRET = os.getenv("SECRET_KEY") or secrets.token_hex(32)  # unset: logins reset on restart
Base.metadata.create_all(engine)
migrate()
app = FastAPI(title="InvenTrack API")
FRONTEND_DIR = Path(__file__).parents[2] / "frontend"
app.mount("/assets", StaticFiles(directory=FRONTEND_DIR / "assets"), name="assets")

def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 600_000).hex()

def iso(dt):
    """Times are stored as UTC without a zone; say so, or browsers read them as local time."""
    return dt.replace(tzinfo=timezone.utc).isoformat() if dt else ""

def safe_cell(value):
    """Stop spreadsheet apps running user text as a formula."""
    value = str(value or "")
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value

@app.get("/health")
def health():
    return {"status": "ok"}

def get_db():
    with Session() as db:
        yield db

def current(authorization: str = Header(""), db=Depends(get_db)):
    try:
        uid = jwt.decode(authorization.removeprefix("Bearer "), SECRET, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError:
        raise HTTPException(401, "Please sign in again")
    return db.get(User, int(uid)) or _fail(401, "Account not found")

def _fail(code, msg):
    raise HTTPException(code, msg)

def owner(u=Depends(current)):
    return u if u.role == "owner" else _fail(403, "Owner access required")

def token(u):
    t = jwt.encode({"sub": str(u.id), "exp": int(time.time()) + 8 * 3600}, SECRET, "HS256")
    return {"token": t, "role": u.role, "email": u.email}

def save(db, user, action):
    db.add(Audit(shop_id=user.shop_id, user_id=user.id, action=action))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        _fail(409, "That record already exists or breaks a rule")

def as_dict(o):
    return {c.name: getattr(o, c.name) for c in o.__table__.columns if c.name != "password"}

class Login(BaseModel):
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=100)

class Register(Login):
    shop: str = Field(min_length=1, max_length=120)

class ProductIn(BaseModel):
    sku: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=120)
    cost: int | None = Field(None, ge=0, le=10**8)
    price: int | None = Field(None, ge=0, le=10**8)
    cost_price: float | None = Field(None, ge=0, le=10**6)
    selling_price: float | None = Field(None, ge=0, le=10**6)
    stock: int = Field(ge=0, le=10**6)
    max_stock: int | None = Field(None, ge=0, le=10**6)
    reorder_level: int = Field(5, ge=0, le=10**6)
    category: str = "General"
    supplier: str = ""
    _max_given: bool = PrivateAttr(False)

    @model_validator(mode="after")
    def normalize_money(self):
        if self.cost is None and self.cost_price is not None:
            self.cost = round(self.cost_price * 100)
        if self.price is None and self.selling_price is not None:
            self.price = round(self.selling_price * 100)
        if self.cost is None or self.price is None:
            raise ValueError("Provide cost_price and selling_price")
        self._max_given = self.max_stock is not None
        if self.max_stock is None:
            self.max_stock = max(self.stock, self.reorder_level * 2)
        return self

class Item(BaseModel):
    product_id: int
    qty: int = Field(gt=0, le=10000)
    discount: int = Field(0, ge=0)

@app.post("/api/register")
def register(b: Register, db=Depends(get_db)):
    if db.query(User).filter_by(email=b.email.lower()).first():
        _fail(409, "Email already registered")
    shop = Shop(name=b.shop); db.add(shop); db.flush()
    u = User(shop_id=shop.id, email=b.email.lower(), password=hash_pw(b.password), role="owner")
    db.add(u); db.commit()
    return token(u)

@app.post("/api/login")
def login(b: Login, db=Depends(get_db)):
    u = db.query(User).filter_by(email=b.email.lower()).first()
    if not u or not hmac.compare_digest(hash_pw(b.password, u.password.split("$")[0]), u.password):
        _fail(401, "Wrong email or password")
    return token(u)

@app.post("/api/staff")
def add_staff(b: Login, u=Depends(owner), db=Depends(get_db)):
    db.add(User(shop_id=u.shop_id, email=b.email.lower(), password=hash_pw(b.password), role="staff"))
    save(db, u, "added staff")
    return {"ok": True}

@app.get("/api/products")
def products(u=Depends(current), db=Depends(get_db)):
    return [
        as_dict(p) | {"cost_price": p.cost / 100, "selling_price": p.price / 100,
                      "category": "General", "supplier": ""}
        for p in db.query(Product).filter_by(shop_id=u.shop_id).order_by(Product.name)
    ]

@app.post("/api/products")
def add_product(b: ProductIn, u=Depends(owner), db=Depends(get_db)):
    db.add(Product(shop_id=u.shop_id, sku=b.sku, name=b.name, cost=b.cost, price=b.price,
                   stock=b.stock, max_stock=b.max_stock, reorder_level=b.reorder_level))
    save(db, u, f"added product {b.sku}")
    return {"ok": True}

def own_product(db, u, pid):
    p = db.get(Product, pid)
    return p if p and p.shop_id == u.shop_id else _fail(404, "Product not found")

@app.put("/api/products/{pid}")
def edit_product(pid: int, b: ProductIn, u=Depends(owner), db=Depends(get_db)):
    p = own_product(db, u, pid)
    if not b._max_given:
        b.max_stock = p.max_stock  # the edit form doesn't send it; keep what's saved
    for k in ("sku", "name", "cost", "price", "stock", "max_stock", "reorder_level"):
        setattr(p, k, getattr(b, k))
    save(db, u, f"edited product {b.sku}")
    return {"ok": True}

@app.delete("/api/products/{pid}")
def delete_product(pid: int, u=Depends(owner), db=Depends(get_db)):
    p = own_product(db, u, pid)
    if db.query(Line).filter_by(product_id=pid).first():
        _fail(409, "This product has sales history and cannot be deleted")
    db.query(Case).filter_by(shop_id=u.shop_id, kind="excess", ref=pid).delete()
    db.delete(p); save(db, u, f"deleted product {p.sku}")
    return {"ok": True}

@app.post("/api/import/products")
def import_csv(text: str = Body(media_type="text/csv", max_length=500_000), u=Depends(owner), db=Depends(get_db)):
    n = 0
    for n, row in enumerate(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))), 1):
        try:
            item = ProductIn(**{k: v for k, v in row.items() if v not in ("", None)})
        except (ValueError, TypeError):
            _fail(422, f"Row {n} is invalid; nothing was imported")
        db.add(Product(shop_id=u.shop_id, sku=item.sku, name=item.name, cost=item.cost, price=item.price,
                       stock=item.stock, max_stock=item.max_stock, reorder_level=item.reorder_level))
    save(db, u, f"imported {n} products")
    return {"imported": n}

@app.post("/api/invoices")
def bill(payload: dict | list = Body(...), u=Depends(current), db=Depends(get_db)):
    raw_items = payload if isinstance(payload, list) else payload.get("items", [])
    if not raw_items or len(raw_items) > 100:
        _fail(422, "Add between 1 and 100 invoice items")
    try:
        discount_pct = float(payload.get("discount_percent", 0)) if isinstance(payload, dict) else 0
        parsed = [(raw, int(raw["product_id"]), int(raw.get("quantity", raw.get("qty", 0))),
                   int(raw.get("discount", 0))) for raw in raw_items]
    except (AttributeError, KeyError, TypeError, ValueError):
        _fail(422, "Each item needs a product and a whole-number quantity")
    if not 0 <= discount_pct <= 100:
        _fail(422, "Discount must be between 0 and 100 percent")
    prepared = []
    subtotal = 0
    for raw, pid, qty, discount in parsed:
        p = own_product(db, u, pid)
        if qty <= 0 or qty > 10000:
            _fail(422, "Quantity must be between 1 and 10000")
        if p.stock < qty:
            _fail(409, f"Not enough stock of {p.name}")
        line_total = qty * p.price
        subtotal += line_total
        prepared.append((p, qty, line_total, discount if "qty" in raw else 0))
    total_discount = round(subtotal * discount_pct / 100)
    if not isinstance(payload, list) and raw_items and "discount" in raw_items[0]:
        total_discount = sum(x[3] for x in prepared)
    if total_discount > subtotal:
        _fail(422, "Discount is larger than the invoice value")
    shop = db.get(Shop, u.shop_id)
    inv = Invoice(shop_id=u.shop_id, user_id=u.id, gst_pct=shop.gst_pct); db.add(inv); db.flush()
    remaining_discount = total_discount
    remaining_subtotal = subtotal
    for p, qty, line_total, explicit_discount in prepared:
        line_discount = min(line_total, explicit_discount) if explicit_discount else (
            min(line_total, round(remaining_discount * line_total / max(1, remaining_subtotal)))
        )
        remaining_discount -= line_discount
        remaining_subtotal -= line_total
        done = db.execute(update(Product).where(Product.id == p.id, Product.stock >= qty)
                          .values(stock=Product.stock - qty))
        if not done.rowcount:
            db.rollback()
            _fail(409, f"Not enough stock of {p.name}")
        line = Line(invoice_id=inv.id, product_id=p.id, qty=qty, unit_price=p.price, discount=line_discount)
        db.add(line); db.flush()
        intel.flag_discount(db, shop, line, inv, p.sku)
    save(db, u, f"billed invoice {inv.id}")
    return {"invoice": inv.id, "invoice_number": f"INV-{inv.id:06d}"}

@app.post("/api/products/{pid}/count")
def count(pid: int, counted: int = Body(embed=True, ge=0, le=10**6), u=Depends(current), db=Depends(get_db)):
    p = own_product(db, u, pid)
    missing, expected = p.stock - counted, p.stock
    p.stock = counted
    if missing > 0:
        ref = int(db.query(func.count(Audit.id)).scalar()) + 1
        intel.upsert(db, u.shop_id, "stock", ref, f"{missing} missing units of {p.name}", missing * p.cost,
                     {"sku": p.sku, "expected": expected, "counted": counted, "unit_cost": p.cost, "by": u.email})
    save(db, u, f"counted {p.sku}: {expected} -> {counted}")
    return {"missing": max(missing, 0)}

@app.post("/api/scan")
def scan(u=Depends(owner), db=Depends(get_db)):
    return intel.scan(db, u.shop_id)

@app.get("/api/cases")
def cases(u=Depends(owner), db=Depends(get_db)):
    found = db.query(Case).filter_by(shop_id=u.shop_id).order_by(Case.amount.desc()).all()
    return [as_dict(c) | {"recurred": sum(o.kind == c.kind and o.id > c.id for o in found)
                          if c.status == "resolved" else 0} for c in found]

def own_case(db, u, cid):
    c = db.get(Case, cid)
    return c if c and c.shop_id == u.shop_id else _fail(404, "Case not found")

@app.patch("/api/cases/{cid}")
def review(cid: int, status: str = Body(pattern="^(open|resolved|dismissed)$"), note: str = Body("", max_length=500),
           u=Depends(owner), db=Depends(get_db)):
    c = own_case(db, u, cid); c.status, c.note = status, note
    save(db, u, f"case {cid} {status}")
    return {"ok": True}

@app.get("/api/cases/{cid}/explain")
def explain(cid: int, u=Depends(owner), db=Depends(get_db)):
    return intel.explain(own_case(db, u, cid))

@app.get("/api/export/cases")
def export(u=Depends(owner), db=Depends(get_db)):
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["id", "type", "title", "amount_inr", "status", "note"])
    for c in db.query(Case).filter_by(shop_id=u.shop_id):
        w.writerow([c.id, c.kind, safe_cell(c.title), f"{c.amount / 100:.2f}", c.status, safe_cell(c.note)])
    return Response(out.getvalue(), media_type="text/csv")

@app.get("/api/settings")
def settings(u=Depends(current), db=Depends(get_db)):
    return as_dict(db.get(Shop, u.shop_id))

@app.put("/api/settings")
def set_settings(max_discount_pct: int = Body(embed=True, ge=0, le=100), u=Depends(owner), db=Depends(get_db)):
    db.get(Shop, u.shop_id).max_discount_pct = max_discount_pct
    save(db, u, f"discount limit {max_discount_pct}%")
    return {"ok": True}

@app.get("/")
def index():
    return FileResponse(Path(__file__).parents[2] / "frontend" / "index.html")


# Compatibility API for the full InvenTrack dashboard UI.
class AuthRegister(BaseModel):
    store_name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)
    password: str = Field(min_length=8, max_length=100)

def dashboard_user(u, db):
    shop = db.get(Shop, u.shop_id)
    return {"id": u.id, "email": u.email, "store_name": shop.name if shop else "My Store", "role": u.role}

@app.post("/api/auth/login")
def dashboard_login(b: Login, db=Depends(get_db)):
    u = db.query(User).filter_by(email=b.email.lower()).first()
    if not u or not hmac.compare_digest(hash_pw(b.password, u.password.split("$")[0]), u.password):
        _fail(401, "Wrong email or password")
    return {"access_token": token(u)["token"], "user": dashboard_user(u, db)}

@app.post("/api/auth/register")
def dashboard_register(b: AuthRegister, db=Depends(get_db)):
    if db.query(User).filter_by(email=b.email.lower()).first():
        _fail(409, "Email already registered")
    shop = Shop(name=b.store_name); db.add(shop); db.flush()
    u = User(shop_id=shop.id, email=b.email.lower(), password=hash_pw(b.password), role="owner")
    db.add(u); db.commit()
    return {"access_token": token(u)["token"], "user": dashboard_user(u, db)}

def invoice_payload(inv, db):
    lines = db.query(Line).filter_by(invoice_id=inv.id).all()
    subtotal = sum(x.qty * x.unit_price for x in lines)
    discount = sum(x.discount for x in lines)
    gst = round((subtotal - discount) * inv.gst_pct / 100)
    items = []
    for x in lines:
        product = db.get(Product, x.product_id)
        items.append({"product_id": x.product_id, "product_name": product.name if product else "Product",
                      "quantity": x.qty, "unit_price": x.unit_price / 100,
                      "discount": x.discount / 100})
    return {"id": inv.id, "invoice_number": f"INV-{inv.id:06d}",
            "created_at": iso(inv.created),
            "items": items, "subtotal": subtotal / 100, "discount": discount / 100,
            "gst": gst / 100, "total": (subtotal - discount + gst) / 100}

@app.get("/api/invoices")
def dashboard_invoices(u=Depends(current), db=Depends(get_db)):
    rows = db.query(Invoice).filter_by(shop_id=u.shop_id).order_by(Invoice.created.desc()).all()
    return [invoice_payload(x, db) for x in rows]

@app.get("/api/summary")
def dashboard_summary(u=Depends(current), db=Depends(get_db)):
    ps = db.query(Product).filter_by(shop_id=u.shop_id).all()
    invs = db.query(Invoice).filter_by(shop_id=u.shop_id).order_by(Invoice.created.desc()).all()
    cases = db.query(Case).filter(Case.shop_id == u.shop_id, Case.status.in_(intel.OPEN)).all()
    invoices = [invoice_payload(x, db) for x in invs]
    low = [p for p in ps if p.stock <= p.reorder_level]
    return {"revenue": round(sum(x["total"] for x in invoices), 2),
            "invoice_count": len(invoices), "potential_impact": sum(x.amount for x in cases) / 100,
            "low_stock_count": len(low), "open_cases": len(cases),
            "recent_invoices": invoices[:8],
            "low_stock_products": [{"name": p.name, "stock": p.stock, "reorder_level": p.reorder_level} for p in low]}

def dashboard_case(c):
    status = {"open": "New", "reviewing": "Under Investigation", "approved": "Approved",
              "resolved": "Resolved", "dismissed": "Dismissed"}.get(c.status, "New")
    severity = "Critical" if c.amount >= 100000 else "High" if c.amount >= 25000 else "Medium" if c.amount else "Low"
    category = {"discount": "Discount exception", "stock": "Stock discrepancy",
                "excess": "Excess inventory", "anomaly": "Unusual transaction"}.get(c.kind, c.kind.title())
    return {"id": c.id, "title": c.title, "category": category, "severity": severity,
            "potential_impact": c.amount / 100, "details": intel.describe(c.kind, c.evidence),
            "status": status, "created_at": iso(c.created)}

@app.get("/api/loss-cases")
def dashboard_loss_cases(u=Depends(owner), db=Depends(get_db)):
    rows = db.query(Case).filter_by(shop_id=u.shop_id).order_by(Case.created.desc()).all()
    return [dashboard_case(x) for x in rows]

@app.patch("/api/loss-cases/{cid}")
def dashboard_update_case(cid: int, body: dict = Body(...), u=Depends(owner), db=Depends(get_db)):
    c = own_case(db, u, cid)
    requested = body.get("status", "New")
    statuses = {"New": "open", "Under Investigation": "reviewing", "Approved": "approved",
                "Resolved": "resolved", "Dismissed": "dismissed"}
    if requested not in statuses:
        _fail(422, "Unknown case status")
    c.status = statuses[requested]
    if "note" in body:
        c.note = str(body["note"])[:500]
    save(db, u, f"case {cid} status {requested}")
    return dashboard_case(c)

@app.get("/api/policies")
def dashboard_get_policies(u=Depends(current), db=Depends(get_db)):
    shop = db.get(Shop, u.shop_id)
    return {"max_discount_percent": shop.max_discount_pct, "gst_percent": shop.gst_pct}

@app.put("/api/policies")
def dashboard_set_policies(body: dict = Body(...), u=Depends(owner), db=Depends(get_db)):
    shop = db.get(Shop, u.shop_id)
    try:
        pct = int(body.get("max_discount_percent", shop.max_discount_pct))
        gst = int(body.get("gst_percent", shop.gst_pct))
    except (TypeError, ValueError):
        _fail(422, "Rates must be whole numbers")
    if not (0 <= pct <= 100 and 0 <= gst <= 100):
        _fail(422, "Rates must be between 0 and 100")
    shop.max_discount_pct, shop.gst_pct = pct, gst
    save(db, u, f"business policy updated: max discount {pct}%, GST {gst}%")
    return {"max_discount_percent": pct, "gst_percent": gst}

@app.get("/api/audit")
def dashboard_audit(u=Depends(current), db=Depends(get_db)):
    rows = db.query(Audit).filter_by(shop_id=u.shop_id).order_by(Audit.at.desc()).limit(100).all()
    return [{"action": x.action, "details": x.action,
             "created_at": iso(x.at)} for x in rows]

@app.get("/api/analytics/profit")
def dashboard_profit(u=Depends(current), db=Depends(get_db)):
    invs = db.query(Invoice).filter_by(shop_id=u.shop_id).all()
    lines = [x for inv in invs for x in db.query(Line).filter_by(invoice_id=inv.id).all()]
    sales = sum(x.qty * x.unit_price - x.discount for x in lines)
    costs = sum(x.qty * (db.get(Product, x.product_id).cost if db.get(Product, x.product_id) else 0) for x in lines)
    return {"gross_sales": sales / 100, "cost_of_goods": costs / 100,
            "gross_profit": (sales - costs) / 100,
            "note": "Calculated from recorded invoices and current product costs. Tax and operating expenses are not included."}

@app.post("/api/ml/analyze")
def dashboard_ml(u=Depends(owner), db=Depends(get_db)):
    scan = intel.scan(db, u.shop_id)
    invs = db.query(Invoice).filter_by(shop_id=u.shop_id).order_by(Invoice.created.desc()).all()
    cases = db.query(Case).filter(Case.shop_id == u.shop_id, Case.status.in_(intel.OPEN)).all()
    anomaly_line_ids = {c.ref for c in db.query(Case).filter_by(shop_id=u.shop_id, kind="anomaly").all()}
    over_limit = {c.ref for c in db.query(Case).filter_by(shop_id=u.shop_id, kind="discount").all()}
    results = []
    for inv in invs:
        lines = db.query(Line).filter_by(invoice_id=inv.id).all()
        amount = sum(x.qty * x.unit_price - x.discount for x in lines)
        discount = sum(x.discount for x in lines)
        flagged = any(x.id in anomaly_line_ids for x in lines)
        cost = sum(x.qty * (db.get(Product, x.product_id).cost if db.get(Product, x.product_id) else 0) for x in lines)
        results.append({"transaction": f"INV-{inv.id:06d}", "amount": amount / 100,
                        "item_count": sum(x.qty for x in lines),
                        "discount_percent": round(discount * 100 / max(1, sum(x.qty*x.unit_price for x in lines)), 1),
                        "gross_profit": (amount - cost) / 100, "is_anomaly": flagged,
                        "rule_flags": ["Discount above limit"] if any(x.id in over_limit for x in lines) else [], "note": "Review invoice and supporting records."})
    recommendations = [{"title": c.title, "evidence": intel.describe(c.kind, c.evidence),
                        "action": intel.ADVICE.get(c.kind, "Review the supporting records."),
                        "priority": "High" if c.amount >= 25000 else "Normal"} for c in cases]
    return {"mode": "Isolation Forest + business rules" if scan["ml_ran"] else "Business rules only",
            "model_ran": scan["ml_ran"], "available_transactions": scan["lines_checked"],
            "required_transactions": 30, "results": results, "recommendations": recommendations,
            "summary": {"flagged_transactions": sum(1 for x in results if x["is_anomaly"] or x["rule_flags"]),
                        "estimated_below_cost_loss": sum(max(0, -x["gross_profit"]) for x in results),
                        "products_needing_review": sum(1 for p in db.query(Product).filter_by(shop_id=u.shop_id).all() if p.stock <= p.reorder_level)},
            "disclaimer": "Anomaly signals require human review. They are not proof of fraud."}

@app.post("/api/assistant")
async def dashboard_assistant(body: dict = Body(...), u=Depends(current), db=Depends(get_db)):
    from .assistant import answer_assistant
    ps = db.query(Product).filter_by(shop_id=u.shop_id).all()
    invs = db.query(Invoice).filter_by(shop_id=u.shop_id).all()
    cases = db.query(Case).filter(Case.shop_id == u.shop_id, Case.status.in_(intel.OPEN)).all()
    low = [p for p in ps if p.stock <= p.reorder_level]
    revenue = sum(invoice_payload(x, db)["total"] for x in invs)
    store_context = {
        "store_name": db.get(Shop, u.shop_id).name if db.get(Shop, u.shop_id) else "Store",
        "product_count": len(ps),
        "products": [{"name": p.name, "sku": p.sku, "stock": p.stock,
                      "reorder_level": p.reorder_level, "selling_price_inr": p.price / 100}
                     for p in ps[:100]],
        "low_stock_products": [{"name": p.name, "stock": p.stock} for p in low[:30]],
        "invoice_count": len(invs),
        "revenue_inr": round(revenue, 2),
        "open_cases": len(cases),
        "potential_impact_inr": round(sum(x.amount for x in cases) / 100, 2),
    }
    question = str(body.get("question", ""))[:4000]
    history = body.get("history", [])
    if not isinstance(history, list):
        history = []
    answer = await answer_assistant(question, history, store_context)
    return {"answer": answer}

@app.get("/api/reports/invoices.csv")
def dashboard_invoice_csv(u=Depends(current), db=Depends(get_db)):
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["invoice_number", "created_at", "subtotal_inr", "discount_inr", "gst_inr", "total_inr"])
    for inv in db.query(Invoice).filter_by(shop_id=u.shop_id).order_by(Invoice.created.desc()):
        row = invoice_payload(inv, db)
        w.writerow([row["invoice_number"], row["created_at"], row["subtotal"], row["discount"], row["gst"], row["total"]])
    return Response(out.getvalue(), media_type="text/csv")


@app.post("/api/products/import-csv")
async def dashboard_import_csv(file: UploadFile = File(...), u=Depends(owner), db=Depends(get_db)):
    try:
        raw = (await file.read(500_001)).decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail(422, "Save the file as CSV UTF-8 and try again")
    if len(raw) > 500_000:
        _fail(413, "CSV file is too large")
    reader = csv.DictReader(io.StringIO(raw))
    imported = 0
    duplicates = []
    for row in reader:
        try:
            item = ProductIn(**{k: v for k, v in row.items() if v not in ("", None)})
            exists = db.query(Product).filter_by(shop_id=u.shop_id, sku=item.sku).first()
            if exists:
                duplicates.append(item.sku)
                continue
            db.add(Product(shop_id=u.shop_id, sku=item.sku, name=item.name, cost=item.cost, price=item.price,
                           stock=item.stock, max_stock=item.max_stock, reorder_level=item.reorder_level))
            imported += 1
        except Exception as exc:
            db.rollback()
            _fail(422, f"Invalid CSV row: {exc}")
    save(db, u, f"imported {imported} products")
    return {"message": f"Imported {imported} products.", "duplicate_skus": duplicates}

@app.get("/api/reports/cases.csv")
def dashboard_case_csv(u=Depends(owner), db=Depends(get_db)):
    out = io.StringIO(); w = csv.writer(out)
    w.writerow(["id", "category", "title", "potential_impact_inr", "status", "evidence"])
    for c in db.query(Case).filter_by(shop_id=u.shop_id).order_by(Case.created.desc()):
        w.writerow([c.id, c.kind, safe_cell(c.title), c.amount / 100, c.status,
                    safe_cell(intel.describe(c.kind, c.evidence))])
    return Response(out.getvalue(), media_type="text/csv")
