"""End-to-end API tests for the daily audit workflow and its guards.

The detector is replaced by a scripted test double so counts are deterministic.
This exists only in tests; the application refuses analysis without a model.
"""
from __future__ import annotations

import csv
import io
import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.db import connect, init_db
from app.detector import Detection, ProductDef, detector
from app.config import settings
from app.main import app
from app.services import sync_products, today

TODAY = today()  # business date in the store timezone (Asia/Kolkata)
PRODUCTS = [ProductDef("CRS", "Croissant", "croissant"), ProductDef("MUF", "Muffin", "muffin"),
            ProductDef("DNT", "Donut", "donut")]
_seed = [0]


def photo(sharp: bool = True) -> bytes:
    """A unique 800x600 JPEG. Random texture is sharp; a flat fill is 'blurry'."""
    _seed[0] += 1
    rng = np.random.default_rng(_seed[0])
    if sharp:
        img = rng.integers(0, 255, (600, 800, 3), dtype=np.uint8)
    else:
        img = np.full((600, 800, 3), 128, np.uint8)
    ok, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()


class ScriptedDetector:
    def __init__(self):
        self.queue: list[dict[str, tuple[int, int]]] = []

    def __call__(self, image):
        counts = self.queue.pop(0)
        out = []
        for pid, (n, low) in counts.items():
            for i in range(n):
                conf = 0.4 if i < low else 0.9
                out.append(Detection(pid, conf, 10 + i, 10, 50 + i, 50))
        return out


@pytest.fixture(scope="module")
def env():
    init_db()
    script = ScriptedDetector()
    detector.state, detector.products = "ready", PRODUCTS
    detector.model_name, detector.model_sha256 = "test-double.pt", "0" * 64
    detector.detect = script  # type: ignore[method-assign]
    conn = connect()
    sync_products(conn, PRODUCTS)
    conn.close()
    yield script


def use_cabinet(cabinet: str) -> None:
    """Point the built-in operator at another cabinet to get a fresh daily session."""
    object.__setattr__(settings, "cabinet_id", cabinet)


def client() -> TestClient:
    c = TestClient(app)
    c.__enter__()
    return c


def capture(c: TestClient, sid: int, phase: str, script: ScriptedDetector, counts: dict) -> dict:
    r = c.post(f"/api/sessions/{sid}/images", data={"phase": phase, "source": "upload"},
               files={"image": ("p.jpg", photo(), "image/jpeg")})
    assert r.status_code == 200, r.text
    script.queue.append(counts)
    r = c.post(f"/api/sessions/{sid}/captures", json={"phase": phase, "image_id": r.json()["id"]})
    assert r.status_code == 200, r.text
    return r.json()


def sales_csv(rows: list[tuple[str, str, int, str]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["transaction_id", "timestamp", "product_name", "quantity"])
    w.writerows([(t, ts, p, q) for t, p, q, ts in rows])
    return buf.getvalue().encode()


def test_operator_is_automatic(env):
    me = TestClient(app).get("/api/auth/me").json()
    assert (me["store_id"], me["cabinet_id"]) == ("ST001", "CAB1")


def test_full_daily_workflow(env):
    script = env
    vendor = mgr = client()

    assert vendor.get("/api/session/today").json()["state"] is None
    state = vendor.post("/api/session/today").json()["state"]
    sid = state["session"]["id"]
    assert state["session"]["store_id"] == "ST001" and state["session"]["business_date"] == TODAY
    assert state["stages"]["opening"] == "active"

    # Reconcile with nothing: refused, nothing treated as zero, alerts raised.
    r = vendor.post(f"/api/sessions/{sid}/reconcile")
    assert r.status_code == 409
    cats = {i["category"] for i in r.json()["issues"]}
    assert {"missing_opening", "missing_closing", "missing_sales"} <= cats

    # Closing is blocked until opening is confirmed.
    r = vendor.post(f"/api/sessions/{sid}/images", data={"phase": "closing", "source": "upload"},
                    files={"image": ("c.jpg", photo(), "image/jpeg")})
    assert r.status_code == 409

    # Blurry image rejected with a short message.
    r = vendor.post(f"/api/sessions/{sid}/images", data={"phase": "opening", "source": "camera"},
                    files={"image": ("b.jpg", photo(sharp=False), "image/jpeg")})
    assert r.status_code == 422 and "blurry" in r.json()["message"].lower()

    # Retake: first analysis is superseded by the second.
    capture(vendor, sid, "opening", script, {"CRS": (7, 0)})
    opening = capture(vendor, sid, "opening", script, {"CRS": (10, 0), "MUF": (5, 0), "DNT": (4, 0)})
    assert opening["ai_total"] == 19 and opening["status"] == "analysed"
    r = vendor.post(f"/api/captures/{opening['id']}/confirm")
    assert r.status_code == 200 and r.json()["status"] == "confirmed"
    assert vendor.post(f"/api/captures/{opening['id']}/confirm").status_code == 409

    # Duplicate image: exact same bytes are refused.
    dup = photo()
    vendor.post(f"/api/sessions/{sid}/images", data={"phase": "closing", "source": "upload"},
                files={"image": ("d.jpg", dup, "image/jpeg")})
    r = vendor.post(f"/api/sessions/{sid}/images", data={"phase": "closing", "source": "upload"},
                    files={"image": ("d.jpg", dup, "image/jpeg")})
    assert r.status_code == 422 and r.json()["code"] == "duplicate"

    # Stock adjustments, evidence required, manager approval with separation of duties.
    add = vendor.post(f"/api/sessions/{sid}/adjustments",
                      data={"type": "add", "product_id": "CRS", "quantity": "4", "reason": "Fresh batch"},
                      files={"evidence": ("e.jpg", photo(), "image/jpeg")}).json()
    waste = vendor.post(f"/api/sessions/{sid}/adjustments",
                        data={"type": "wastage", "product_id": "MUF", "quantity": "1", "reason": "Damaged"},
                        files={"evidence": ("e.jpg", photo(), "image/jpeg")}).json()
    rejected = vendor.post(f"/api/sessions/{sid}/adjustments",
                           data={"type": "wastage", "product_id": "DNT", "quantity": "3", "reason": "Expired"},
                           files={"evidence": ("e.jpg", photo(), "image/jpeg")}).json()
    assert mgr.post(f"/api/adjustments/{add['id']}/decision", json={"approve": True}).status_code == 200
    assert mgr.post(f"/api/adjustments/{waste['id']}/decision", json={"approve": True}).status_code == 200
    assert mgr.post(f"/api/adjustments/{rejected['id']}/decision", json={"approve": False}).status_code == 200
    assert mgr.post(f"/api/adjustments/{add['id']}/decision", json={"approve": False}).status_code == 409

    # Closing (independent count) with one uncertain detection on donuts.
    closing = capture(vendor, sid, "closing", script, {"CRS": (12, 0), "MUF": (1, 0), "DNT": (6, 1)})
    assert vendor.post(f"/api/captures/{closing['id']}/confirm").status_code == 200
    r = vendor.post(f"/api/sessions/{sid}/adjustments",
                    data={"type": "add", "product_id": "CRS", "quantity": "1"},
                    files={"evidence": ("e.jpg", photo(), "image/jpeg")})
    assert r.status_code == 409  # adjustments close with the closing count

    # Correction request on opening muffins (AI said 5, vendor says 4); AI count preserved.
    r = vendor.post(f"/api/captures/{opening['id']}/corrections",
                    json={"product_id": "MUF", "quantity": 4, "reason": "One muffin counted twice"})
    corr_id = r.json()["id"]
    assert not vendor.get(f"/api/sessions/{sid}").json()["state"]["readiness"]["ready"]
    assert mgr.post(f"/api/corrections/{corr_id}/decision", json={"approve": True}).status_code == 200
    st = vendor.get(f"/api/sessions/{sid}").json()["state"]
    muf = next(i for i in st["opening"]["items"] if i["product_id"] == "MUF")
    assert (muf["ai_quantity"], muf["quantity"]) == (5, 4)

    # Sales CSV validation.
    bad = sales_csv([("T1", "Croissant", 1, f"{TODAY} 09:00"), ("T2", "Bagel", 1, f"{TODAY} 09:05"),
                     ("T3", "Muffin", 1, "2001-01-01 09:00"), ("T1", "Croissant", 1, f"{TODAY} 09:10")])
    r = vendor.post(f"/api/sessions/{sid}/sales", files={"file": ("bad.csv", bad, "text/csv")})
    assert r.status_code == 422 and len(r.json()["issues"]) == 3
    good = sales_csv([("T1", "Croissant", 2, f"{TODAY} 09:00"), ("T2", "Muffin", 2, f"{TODAY} 10:00"),
                      ("T2", "Donut", 1, f"{TODAY} 10:00")])
    r = vendor.post(f"/api/sessions/{sid}/sales", files={"file": ("sales.csv", good, "text/csv")})
    assert r.status_code == 200, r.text
    assert r.json()["total_quantity"] == 5
    again = sales_csv([("T1", "Croissant", 2, f"{TODAY} 09:00")])
    assert vendor.post(f"/api/sessions/{sid}/sales",
                       files={"file": ("again.csv", again, "text/csv")}).status_code == 422

    # Provisional dashboard before reconciliation.
    dash = vendor.get("/api/dashboard").json()
    assert dash["reconciled_at"] is None
    assert vendor.get("/api/dashboard/export.csv").status_code == 409

    # Reconcile.
    assert vendor.get(f"/api/sessions/{sid}").json()["state"]["readiness"]["ready"]
    r = vendor.post(f"/api/sessions/{sid}/reconcile")
    assert r.status_code == 200, r.text
    rows = {x["product_id"]: x for x in r.json()["rows"]}
    # CRS: 10 + 4 - 2 - 0 = 12, actual 12 -> Matched
    assert (rows["CRS"]["expected"], rows["CRS"]["actual"], rows["CRS"]["status"]) == (12, 12, "Matched")
    # MUF: 4 (corrected) + 0 - 2 - 1 = 1, actual 1 -> Matched
    assert (rows["MUF"]["expected"], rows["MUF"]["status"]) == (1, "Matched")
    # DNT: 4 - 1 = 3, actual 6 -> +3, but closing had an uncertain detection
    assert (rows["DNT"]["difference"], rows["DNT"]["status"]) == (3, "Verification Required")
    totals = r.json()["totals"]
    assert totals["opening"] == 18 and totals["added"] == 4 and totals["wasted"] == 1
    assert totals["sold"] == 5 and totals["closing"] == 19 and totals["shortage_units"] == 0

    # Locked afterwards.
    assert vendor.post(f"/api/sessions/{sid}/reconcile").status_code == 409
    assert vendor.post(f"/api/sessions/{sid}/sales", files={"file": ("x.csv", good, "text/csv")}).status_code in (409,)

    # Export.
    r = vendor.get("/api/dashboard/export.csv")
    assert r.status_code == 200
    lines = list(csv.DictReader(io.StringIO(r.text)))
    assert len(lines) == 3 and lines[0]["store_id"] == "ST001" and lines[0]["opening_evidence"].startswith("image:")

    # Alerts: genuine, store-scoped, history preserved.
    alerts = mgr.get("/api/alerts?status=all").json()["alerts"]
    cats = {a["category"] for a in alerts}
    assert {"duplicate_image", "unreliable_count", "invalid_sales", "missing_opening"} <= cats
    target = next(a for a in alerts if a["category"] == "unreliable_count" and a["product_id"] == "DNT")
    detail = mgr.get(f"/api/alerts/{target['id']}").json()
    assert detail["evidence"]["closing"]["id"] == closing["id"]
    assert mgr.post(f"/api/alerts/{target['id']}/resolve", json={}).status_code == 422
    assert mgr.post(f"/api/alerts/{target['id']}/acknowledge", json={}).status_code == 200
    assert mgr.post(f"/api/alerts/{target['id']}/resolve", json={"note": "Recounted, 6 donuts"}).status_code == 200
    history = [h["action"] for h in mgr.get(f"/api/alerts/{target['id']}").json()["history"]]
    assert history == ["created", "acknowledged", "resolved"]
    for a in alerts:
        assert "theft" not in a["message"].lower() and "fraud" not in a["message"].lower()


def test_cross_product_shortage_and_excess_do_not_cancel(env):
    from app.services import compute
    conn = connect()
    try:
        # Build a reconciled-free scenario directly through the API for a second cabinet.
        use_cabinet("CAB2")
        v = client()
        sid = v.post("/api/session/today").json()["state"]["session"]["id"]
        script = detector.detect
        o = capture(v, sid, "opening", script, {"CRS": (5, 0), "MUF": (5, 0)})
        v.post(f"/api/captures/{o['id']}/confirm")
        c = capture(v, sid, "closing", script, {"CRS": (3, 0), "MUF": (7, 0)})
        v.post(f"/api/captures/{c['id']}/confirm")
        v.post(f"/api/sessions/{sid}/sales", files={"file": ("s.csv", sales_csv([]), "text/csv")})
        s = dict(conn.execute("SELECT * FROM sessions WHERE id = ?", (sid,)).fetchone())
        result = compute(conn, s)
        status = {r["product_id"]: r["status"] for r in result["rows"]}
        assert status == {"CRS": "Shortage", "MUF": "Excess"}
        assert result["totals"]["shortage_units"] == 2 and result["totals"]["excess_units"] == 2
    finally:
        conn.close()


def test_model_unavailable_refuses_analysis(env):
    use_cabinet("CAB1")
    v = client()
    saved = detector.state
    detector.state = "unavailable"
    try:
        use_cabinet("CAB3")
        v3 = client()
        sid = v3.post("/api/session/today").json()["state"]["session"]["id"]
        img = v3.post(f"/api/sessions/{sid}/images", data={"phase": "opening", "source": "upload"},
                      files={"image": ("p.jpg", photo(), "image/jpeg")}).json()
        r = v3.post(f"/api/sessions/{sid}/captures", json={"phase": "opening", "image_id": img["id"]})
        assert r.status_code == 503
        assert v3.get(f"/api/sessions/{sid}").json()["state"]["opening"] is None
    finally:
        detector.state = saved
    assert v.get("/api/status").json()["detector"]["state"] == "ready"


def test_audit_log_is_append_only(env):
    import sqlite3
    conn = connect()
    try:
        assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] > 0
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("DELETE FROM audit_log")
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute("UPDATE capture_items SET ai_quantity = 99")
    finally:
        conn.close()
