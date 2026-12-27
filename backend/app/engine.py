"""Detect -> evidence -> rupee impact -> recommendation."""
import logging, os
import httpx
from sklearn.ensemble import IsolationForest
from .db import Case, Invoice, Line, Product, Shop

ADVICE = {"discount": "Require owner approval for discounts above the limit.",
          "stock": "Recount, then check purchases, returns and unbilled movements.",
          "excess": "Pause replenishment. This is tied-up capital, not a confirmed loss.",
          "anomaly": "Unusual pattern, not proof of loss. Check the bill with the staff member."}
MIN_LINES = 30
OPEN = ("open", "reviewing")

def rupees(paise):
    return f"\u20b9{paise / 100:,.2f}"

def describe(kind, e):
    """Evidence (money in paise) as a sentence a shop owner can read."""
    if kind == "discount":
        return (f"INV-{e['invoice']:06d} \u00b7 {e['sku']} \u00b7 {e['qty']} \u00d7 {rupees(e['unit_price'])} \u00b7 "
                f"discount {rupees(e['discount'])}, limit allows {rupees(e['allowed'])}")
    if kind == "stock":
        return (f"{e['sku']} \u00b7 expected {e['expected']}, counted {e['counted']} \u00b7 "
                f"unit cost {rupees(e['unit_cost'])} \u00b7 counted by {e['by']}")
    if kind == "excess":
        return f"{e['sku']} \u00b7 in stock {e['stock']}, maximum {e['max_stock']} \u00b7 unit cost {rupees(e['unit_cost'])}"
    if kind == "anomaly":
        return (f"INV-{e['invoice']:06d} \u00b7 {e['sku']} \u00b7 quantity {e['qty']} \u00b7 "
                f"discount {rupees(e['discount'])}")
    return str(e)

def flag_discount(db, shop, line, inv, sku):
    """Raise a case when a line's discount is above the shop limit. Returns True if it did."""
    allowed = -(-line.qty * line.unit_price * shop.max_discount_pct // 100)  # round up
    if line.discount <= allowed + 1:  # 1 paisa of slack for splitting a bill discount across lines
        return False
    upsert(db, shop.id, "discount", line.id, f"Discount above limit, invoice #{inv.id}", line.discount - allowed,
           {"invoice": inv.id, "sku": sku, "qty": line.qty, "unit_price": line.unit_price,
            "discount": line.discount, "allowed": allowed, "date": inv.created.isoformat()})
    return True

def upsert(db, shop, kind, ref, title, amount, evidence):
    case = db.query(Case).filter_by(shop_id=shop, kind=kind, ref=ref).first()
    if not case:
        db.add(Case(shop_id=shop, kind=kind, ref=ref, title=title, amount=amount, evidence=evidence))
    elif case.status in OPEN:
        case.title, case.amount, case.evidence = title, amount, evidence

def features(line, inv):
    gross = line.qty * line.unit_price
    return [line.qty, line.discount / gross if gross else 0, gross / 100, inv.created.hour]

def outliers(X, contamination=0.05):
    model = IsolationForest(n_estimators=200, contamination=contamination, random_state=42)
    return model.fit_predict(X) == -1

def scan(db, shop_id):
    shop = db.get(Shop, shop_id)
    rows = (db.query(Line, Invoice, Product).join(Invoice, Line.invoice_id == Invoice.id)
            .join(Product, Line.product_id == Product.id).filter(Invoice.shop_id == shop_id).all())
    flagged = set()
    for line, inv, p in rows:
        # A later policy change does not remove cases already raised.
        if flag_discount(db, shop, line, inv, p.sku):
            flagged.add(line.id)
    for p in db.query(Product).filter_by(shop_id=shop_id):
        extra = p.stock - p.max_stock
        if extra > 0:
            upsert(db, shop_id, "excess", p.id, f"{extra} excess units of {p.name}", extra * p.cost,
                   {"sku": p.sku, "stock": p.stock, "max_stock": p.max_stock, "unit_cost": p.cost})
        else:
            db.query(Case).filter_by(shop_id=shop_id, kind="excess", ref=p.id, status="open").delete()
    if len(rows) >= MIN_LINES:
        # Owner feedback: the more anomaly alerts dismissed, the fewer are raised.
        past = db.query(Case).filter_by(shop_id=shop_id, kind="anomaly")
        total, dismissed = past.count(), past.filter_by(status="dismissed").count()
        rate = max(0.01, 0.05 * (1 - dismissed / total)) if total else 0.05
        for (line, inv, p), odd in zip(rows, outliers([features(l, i) for l, i, _ in rows], rate)):
            if odd and line.id not in flagged:
                upsert(db, shop_id, "anomaly", line.id, f"Unusual sale, invoice #{inv.id}", 0,
                       {"invoice": inv.id, "sku": p.sku, "qty": line.qty, "discount": line.discount,
                        "hour_utc": inv.created.hour})
    db.commit()
    return {"lines_checked": len(rows), "ml_ran": len(rows) >= MIN_LINES}

def explain(case):
    key = os.getenv("ANTHROPIC_API_KEY")
    fallback = {"source": "template", "text": f"{case.title}. {ADVICE[case.kind]}"}
    if not key:
        return fallback
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30,
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={"model": os.getenv("LLM_MODEL", "claude-haiku-5-5"), "max_tokens": 300,
                  "messages": [{"role": "user", "content":
                      "In under 80 words, explain this retail exception and suggest an owner-reviewed "
                      "action. Do not call it confirmed loss or invent facts. Money is in paise. "
                      f"Type: {case.kind}. Evidence: {case.evidence}"}]})
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json()["content"])
        return {"source": "llm", "text": text} if text else fallback
    except Exception:
        logging.exception("LLM call failed")
        return fallback
