"""Business-date handling (IST vs UTC), analysis/confirmation separation and the
isolated POC test mode.

Uses the same scripted detector double as test_workflow: counts are known in
advance. The application itself refuses analysis without a real model.
"""
from __future__ import annotations

import csv
import io
import sqlite3
import tempfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import clock, db, sales
from app.config import settings
from app.db import EnvironmentMismatch, connect, init_db, utcnow
from app.detector import Detection, ProductDef, detector
from app.main import app
from app.services import sync_products, today

PRODUCTS = [ProductDef("CRS", "Croissant", "croissant"), ProductDef("MUF", "Muffin", "muffin")]
_seed = [1000]


def photo() -> bytes:
    import cv2
    import numpy as np
    _seed[0] += 1
    img = np.random.default_rng(_seed[0]).integers(0, 255, (600, 800, 3), dtype=np.uint8)
    return cv2.imencode(".jpg", img)[1].tobytes()


class Scripted:
    def __init__(self):
        self.queue: list[dict[str, int]] = []
        self.calls = 0

    def __call__(self, image):
        self.calls += 1
        counts = self.queue.pop(0)
        return [Detection(pid, 0.9, 10 + i, 10, 50 + i, 50) for pid, n in counts.items() for i in range(n)]


def _set(**values):
    for k, v in values.items():
        object.__setattr__(settings, k, v)


@pytest.fixture
def det():
    script = Scripted()
    saved = (detector.state, detector.products, detector.detect)
    detector.state, detector.products = "ready", PRODUCTS
    detector.model_name, detector.model_sha256 = "test-double.pt", "0" * 64
    detector.detect = script  # type: ignore[method-assign]
    yield script
    detector.state, detector.products = saved[0], saved[1]
    detector.detect = saved[2]  # type: ignore[method-assign]


@pytest.fixture
def production(det):
    saved = settings.cabinet_id
    _set(cabinet_id="CAB-DATE")
    init_db()
    conn = connect()
    sync_products(conn, PRODUCTS)
    conn.close()
    yield det
    _set(cabinet_id=saved)


@pytest.fixture
def poc(det):
    """A separate data directory in test mode; restored afterwards."""
    saved = (settings.data_dir, settings.test_mode, settings.cabinet_id)
    _set(data_dir=Path(tempfile.mkdtemp(prefix="bakery_poc_")), test_mode=True, cabinet_id="CAB-POC")
    init_db()
    conn = connect()
    sync_products(conn, PRODUCTS)
    conn.close()
    yield det
    _set(data_dir=saved[0], test_mode=saved[1], cabinet_id=saved[2])


def upload(c: TestClient, sid: int, phase: str, data: bytes):
    return c.post(f"/api/sessions/{sid}/images", data={"phase": phase, "source": "upload"},
                  files={"image": ("p.jpg", data, "image/jpeg")})


def analyse(c, sid, phase, image_id, script, counts):
    script.queue.append(counts)
    return c.post(f"/api/sessions/{sid}/captures", json={"phase": phase, "image_id": image_id})


# ------------------------------------------------------------------ clock

def test_business_date_uses_ist_not_utc_around_midnight():
    # 18:29 UTC = 23:59 IST (same day); 18:30 UTC = 00:00 IST (next day).
    assert clock.business_date(datetime(2026, 12, 10, 18, 29, 59, tzinfo=timezone.utc)) == "2026-12-10"
    assert clock.business_date(datetime(2026, 12, 10, 18, 30, 0, tzinfo=timezone.utc)) == "2026-12-11"
    # 00:30 IST on the 11th is still the 10th in UTC.
    ist = timezone(timedelta(hours=5, minutes=30))
    assert clock.business_date(datetime(2026, 12, 11, 0, 30, tzinfo=ist)) == "2026-12-11"
    assert utcnow().endswith("Z")  # storage stays UTC


def test_sales_timestamps_are_compared_in_store_time():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(db.SCHEMA)
    conn.execute("INSERT INTO products (product_id, name, aliases, created_at) VALUES ('CRS','Croissant','[]','x')")
    # 19:00 UTC on the 10th is 00:30 IST on the 11th: belongs to the 11th.
    data = b"transaction_id,timestamp,product_name,quantity\nT1,2026-12-10T19:00:00Z,Croissant,2\n"
    lines = sales.parse(conn, data, "ST001", "2026-12-11")
    assert lines[0].sold_at == "2026-12-11T00:30:00"
    with pytest.raises(sales.SalesRejected):
        sales.parse(conn, data, "ST001", "2026-12-10")


# ------------------------------------------------------------------ production

def test_stale_session_can_analyse_but_cannot_record(production):
    """The reported bug: a session opened before midnight is still on screen the next day."""
    script = production
    yesterday = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    c = TestClient(app)
    me = c.get("/api/auth/me").json()
    conn = connect()
    sid = conn.execute(
        "INSERT INTO sessions (store_id, cabinet_id, business_date, created_by, created_at) VALUES (?,?,?,?,?)",
        (settings.store_id, settings.cabinet_id, yesterday, me["id"], utcnow())).lastrowid
    conn.close()

    # Upload and AI analysis are not blocked by the business date.
    r = upload(c, sid, "opening", photo())
    assert r.status_code == 200, r.text
    assert r.json()["quality"]["width"] == 800
    r = analyse(c, sid, "opening", r.json()["id"], script, {"CRS": 3, "MUF": 2})
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ai_total"] == 5 and res["status"] == "analysed"
    assert len(res["detections"]) == 5 and res["categories"] == ["Croissant", "Muffin"]
    assert res["image_urls"]["annotated"].endswith("variant=annotated")
    assert {i["product_id"]: i["avg_confidence"] for i in res["items"]} == {"CRS": 0.9, "MUF": 0.9}

    # Recording it as official opening inventory is refused.
    r = c.post(f"/api/captures/{res['id']}/confirm")
    assert r.status_code == 409 and r.json()["code"] == "not_business_date"
    r = c.post(f"/api/sessions/{sid}/adjustments", data={"type": "add", "product_id": "CRS", "quantity": "1"},
               files={"evidence": ("e.jpg", photo(), "image/jpeg")})
    assert r.status_code == 409

    # A client cannot ask production for another date.
    assert c.get(f"/api/session/today?date={yesterday}").status_code == 403
    assert c.post(f"/api/session/today?date={yesterday}").status_code == 403

    # Today's session works end to end.
    state = c.post("/api/session/today").json()["state"]
    assert state["session"]["business_date"] == today()
    tid = state["session"]["id"]
    r = analyse(c, tid, "opening", upload(c, tid, "opening", photo()).json()["id"], script, {"CRS": 4})
    assert c.post(f"/api/captures/{r.json()['id']}/confirm").status_code == 200

    # Production still refuses the exact same photo twice.
    same = photo()
    assert upload(c, tid, "closing", same).status_code == 200
    assert upload(c, tid, "closing", same).json()["code"] == "duplicate"


def test_status_reports_server_business_date(production):
    s = TestClient(app).get("/api/status").json()
    assert s["today"] == today() and s["timezone"] == "Asia/Kolkata" and s["test_mode"] is False


# ------------------------------------------------------------------ POC test mode

def test_poc_mode_is_isolated_and_supports_full_historical_workflow(poc):
    script = poc
    c = TestClient(app)
    assert c.get("/api/status").json()["test_mode"] is True
    day = "2026-11-20"

    state = c.post(f"/api/session/today?date={day}").json()["state"]
    sid = state["session"]["id"]
    assert state["session"]["business_date"] == day
    assert c.get(f"/api/session/today?date=2026-13-40").status_code == 422

    # Same photo analysed repeatedly for model testing: one stored image, several analyses.
    shelf = photo()
    first = upload(c, sid, "opening", shelf).json()
    again = upload(c, sid, "opening", shelf).json()
    assert again["reused"] is True and again["id"] == first["id"]
    analyse(c, sid, "opening", first["id"], script, {"CRS": 9})
    opening = analyse(c, sid, "opening", first["id"], script, {"CRS": 10, "MUF": 6}).json()
    assert script.calls == 2  # genuine inference ran each time
    assert c.post(f"/api/captures/{opening['id']}/confirm").status_code == 200  # historical date allowed

    # Restocking and wastage on a historical test date.
    for t, pid, q, reason in (("add", "CRS", 4, "Fresh batch"), ("wastage", "MUF", 1, "Damaged")):
        r = c.post(f"/api/sessions/{sid}/adjustments", data={"type": t, "product_id": pid, "quantity": str(q),
                                                              "reason": reason},
                   files={"evidence": ("e.jpg", photo(), "image/jpeg")})
        assert r.status_code == 200, r.text
        assert c.post(f"/api/adjustments/{r.json()['id']}/decision", json={"approve": True}).status_code == 200

    # The same shelf photo may be reused as the closing photo of a test day.
    closing_img = upload(c, sid, "closing", shelf)
    assert closing_img.status_code == 200 and closing_img.json()["reused"] is False
    closing = analyse(c, sid, "closing", closing_img.json()["id"], script, {"CRS": 11, "MUF": 3}).json()
    assert c.post(f"/api/captures/{closing['id']}/confirm").status_code == 200

    # Synthetic billing CSV for that date.
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["transaction_id", "timestamp", "product_name", "quantity"])
    w.writerows([("S1", f"{day} 10:00", "Croissant", 3), ("S2", f"{day} 11:00", "Muffin", 2)])
    r = c.post(f"/api/sessions/{sid}/sales", files={"file": ("synthetic.csv", buf.getvalue().encode(), "text/csv")})
    assert r.status_code == 200, r.text

    r = c.post(f"/api/sessions/{sid}/reconcile")
    assert r.status_code == 200, r.text
    rows = {x["product_id"]: x for x in r.json()["rows"]}
    assert (rows["CRS"]["expected"], rows["CRS"]["actual"]) == (11, 11)  # 10 + 4 - 3
    assert (rows["MUF"]["expected"], rows["MUF"]["actual"]) == (3, 3)    # 6 - 2 - 1

    # Test reports are marked as such.
    r = c.get(f"/api/dashboard/export.csv?date={day}")
    assert r.status_code == 200
    assert r.text.startswith("# POC TEST DATA") and "POC_TEST_" in r.headers["content-disposition"]

    # Test records live only in the test database.
    conn = sqlite3.connect(settings.db_path)
    assert conn.execute("SELECT value FROM app_meta WHERE key='environment'").fetchone()[0] == "test"
    conn.close()


def test_test_mode_refuses_to_open_production_database(tmp_path):
    saved = (settings.data_dir, settings.test_mode)
    try:
        _set(data_dir=tmp_path, test_mode=False)
        init_db()                       # stamped production
        _set(test_mode=True)
        with pytest.raises(EnvironmentMismatch):
            init_db()
    finally:
        _set(data_dir=saved[0], test_mode=saved[1])


def test_legacy_database_with_data_is_treated_as_production(tmp_path):
    saved = (settings.data_dir, settings.test_mode)
    try:
        _set(data_dir=tmp_path, test_mode=False)
        # A database created before the environment stamp existed, holding real data.
        conn = connect()
        conn.executescript(db.SCHEMA)
        conn.execute("DROP TABLE app_meta")
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("INSERT INTO sessions (store_id, cabinet_id, business_date, created_by, created_at) "
                     "VALUES ('S','C','2026-01-01',1,'x')")
        conn.close()
        _set(test_mode=True)
        with pytest.raises(EnvironmentMismatch):
            init_db()
        _set(test_mode=False)
        init_db()
        conn = connect()
        assert conn.execute("SELECT value FROM app_meta").fetchone()[0] == "production"
        conn.close()
    finally:
        _set(data_dir=saved[0], test_mode=saved[1])


# ------------------------------------------------------------------ clear today's audit (model testing)

def test_reset_clears_today_and_allows_same_data_again(production):
    script = production
    _set(cabinet_id="CAB-RESET")
    c = TestClient(app)
    sid = c.post("/api/session/today").json()["state"]["session"]["id"]
    shelf = photo()
    bills = ("transaction_id,timestamp,product_name,quantity\n"
             f"R1,{today()} 10:00,Croissant,2\n").encode()
    for phase, counts in (("opening", {"CRS": 5}), ("closing", {"CRS": 3})):
        img = upload(c, sid, phase, shelf if phase == "opening" else photo()).json()
        cap = analyse(c, sid, phase, img["id"], script, counts).json()
        assert c.post(f"/api/captures/{cap['id']}/confirm").status_code == 200
    assert c.post(f"/api/sessions/{sid}/sales", files={"file": ("s.csv", bills, "text/csv")}).status_code == 200
    assert c.post(f"/api/sessions/{sid}/reconcile").status_code == 200
    conn = connect()
    files = [r[0] for r in conn.execute("SELECT path FROM images WHERE session_id = ?", (sid,))]
    conn.close()

    state = c.post("/api/session/reset").json()["state"]
    assert state["session"]["id"] == sid and state["session"]["status"] == "open"  # still one audit per day
    assert state["opening"] is None and state["closing"] is None and state["reconciliation"] is None
    assert not state["sales"]["imported"]
    assert not any(Path(f).exists() for f in files)
    conn = connect()
    for table in ("images", "captures", "sales_transactions", "alerts", "reconciliations"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE session_id = ?", (sid,)).fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM sessions WHERE cabinet_id = 'CAB-RESET'").fetchone()[0] == 1
    assert conn.execute("SELECT 1 FROM audit_log WHERE action = 'session_reset' AND entity_id = ?",
                        (str(sid),)).fetchone()
    conn.close()

    # The same photo and the same billing file can be used again.
    img = upload(c, sid, "opening", shelf)
    assert img.status_code == 200, img.text
    cap = analyse(c, sid, "opening", img.json()["id"], script, {"CRS": 4}).json()
    assert c.post(f"/api/captures/{cap['id']}/confirm").status_code == 200
    assert c.post(f"/api/sessions/{sid}/sales", files={"file": ("s.csv", bills, "text/csv")}).status_code == 200


def test_reset_leaves_other_days_alone(production):
    _set(cabinet_id="CAB-RESET2")
    c = TestClient(app)
    yesterday = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    me = c.get("/api/auth/me").json()
    conn = connect()
    old = conn.execute("INSERT INTO sessions (store_id, cabinet_id, business_date, status, created_by, created_at) "
                       "VALUES (?,?,?,'reconciled',?,?)",
                       (settings.store_id, settings.cabinet_id, yesterday, me["id"], utcnow())).lastrowid
    conn.close()
    assert c.post(f"/api/session/reset?date={yesterday}").status_code == 403  # production: today only
    assert c.post("/api/session/reset").json()["state"]["session"]["business_date"] == today()
    conn = connect()
    assert conn.execute("SELECT status FROM sessions WHERE id = ?", (old,)).fetchone()[0] == "reconciled"
    conn.close()


def test_reset_can_be_disabled(production):
    _set(allow_reset=False)
    try:
        assert TestClient(app).post("/api/session/reset").status_code == 403
    finally:
        _set(allow_reset=True)
