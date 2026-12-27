import os, sys, tempfile
from pathlib import Path
os.environ["DATABASE_URL"] = "sqlite:///" + tempfile.mktemp()
os.environ.pop("ANTHROPIC_API_KEY", None)
sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from fastapi.testclient import TestClient
from app.main import app
c = TestClient(app)

def signup(email):
    r = c.post("/api/register", json={"email": email, "password": "test-pass-1", "shop": "S"})
    return {"Authorization": "Bearer " + r.json()["token"]}

def test_workflow():
    h = signup("a@x.com")
    p = dict(sku="A", name="Item", cost=50000, price=100000, stock=60, max_stock=10)
    assert c.post("/api/products", json=p, headers=h).status_code == 200
    assert c.post("/api/products", json=p, headers=h).status_code == 409
    pid = c.get("/api/products", headers=h).json()[0]["id"]
    for _ in range(20):
        r = c.post("/api/invoices", json=[{"product_id": pid, "qty": 1, "discount": 20000}], headers=h)
        assert r.status_code == 200
    assert c.post(f"/api/products/{pid}/count", json={"counted": 30}, headers=h).json()["missing"] == 10
    assert c.post("/api/scan", headers=h).status_code == 200
    c.post("/api/scan", headers=h)  # repeat scan must not duplicate
    cases = c.get("/api/cases", headers=h).json()
    total = lambda k: sum(x["amount"] for x in cases if x["kind"] == k)
    assert (total("discount"), total("stock"), total("excess")) == (200000, 500000, 1000000)
    cid = cases[0]["id"]
    assert c.patch(f"/api/cases/{cid}", json={"status": "resolved", "note": "=1"}, headers=h).status_code == 200
    assert c.get(f"/api/cases/{cid}/explain", headers=h).json()["source"] == "template"
    assert "'=1" in c.get("/api/export/cases", headers=h).text
    assert c.delete(f"/api/products/{pid}", headers=h).status_code == 409

    other = signup("b@x.com")  # tenant isolation
    assert c.get("/api/cases", headers=other).json() == []
    assert c.get(f"/api/cases/{cid}/explain", headers=other).status_code == 404
    assert c.post(f"/api/products/{pid}/count", json={"counted": 1}, headers=other).status_code == 404

    login = {"email": "s@x.com", "password": "test-pass-1"}
    assert c.post("/api/staff", json=login, headers=h).status_code == 200
    staff = {"Authorization": "Bearer " + c.post("/api/login", json=login).json()["token"]}
    assert c.get("/api/cases", headers=staff).status_code == 403
    assert c.get("/api/products").status_code == 401
    assert c.post("/api/login", json=login | {"password": "wrong-pass"}).status_code == 401
    csv = "sku,name,cost,price,stock,max_stock\nZ,Zed,1,2,3,4\n"
    assert c.post("/api/import/products", content=csv, headers=h | {"Content-Type": "text/csv"}).json() == {"imported": 1}
    assert c.put("/api/settings", json={"max_discount_pct": 15}, headers=h).status_code == 200
    assert c.get("/api/settings", headers=h).json()["max_discount_pct"] == 15
