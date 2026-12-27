import uuid
import test_app  # sets up the temporary database
from test_app import c


def owner():
    r = c.post("/api/auth/register", json={"email": f"{uuid.uuid4().hex}@x.com", "password": "test-pass-1", "store_name": "S"})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def product(h, **extra):
    body = dict(sku="A", name="Item", cost_price=5, selling_price=9.99, stock=50) | extra
    assert c.post("/api/products", json=body, headers=h).status_code == 200
    return c.get("/api/products", headers=h).json()[0]["id"]


def bill(h, pid, pct=0):
    body = {"items": [{"product_id": pid, "quantity": 1}], "discount_percent": pct}
    assert c.post("/api/invoices", json=body, headers=h).status_code == 200


def cases(h):
    return c.get("/api/loss-cases", headers=h).json()


def test_editing_a_product_keeps_its_maximum_stock():
    h = owner(); pid = product(h, max_stock=80)
    edit = dict(sku="A", name="New name", cost_price=5, selling_price=9.99, stock=70)
    assert c.put(f"/api/products/{pid}", json=edit, headers=h).status_code == 200
    assert c.get("/api/products", headers=h).json()[0]["max_stock"] == 80


def test_gst_setting_applies_to_new_invoices_only():
    h = owner(); pid = product(h)
    bill(h, pid)
    saved = c.put("/api/policies", json={"max_discount_percent": 10, "gst_percent": 18}, headers=h).json()
    assert saved["gst_percent"] == 18
    bill(h, pid)
    assert sorted(i["gst"] for i in c.get("/api/invoices", headers=h).json()) == [0.5, 1.8]


def test_discount_is_flagged_when_billed_but_not_at_the_limit():
    h = owner(); pid = product(h)
    bill(h, pid, 10)  # rounds to 1 paisa above an exact 10%
    assert cases(h) == []
    bill(h, pid, 50)
    assert [x["category"] for x in cases(h)] == ["Discount exception"]
    assert "₹" in cases(h)[0]["details"]


def test_case_status_sticks():
    h = owner(); pid = product(h)
    bill(h, pid, 50)
    cid = cases(h)[0]["id"]
    for status in ("Under Investigation", "Approved", "Dismissed", "New"):
        c.patch(f"/api/loss-cases/{cid}", json={"status": status}, headers=h)
        assert cases(h)[0]["status"] == status


def test_bad_input_is_rejected_and_times_have_a_zone():
    h = owner(); pid = product(h)
    assert c.post("/api/invoices", json={"items": [{}]}, headers=h).status_code == 422
    assert c.put("/api/policies", json={"gst_percent": "x"}, headers=h).status_code == 422
    bill(h, pid)
    assert c.get("/api/invoices", headers=h).json()[0]["created_at"].endswith("+00:00")
