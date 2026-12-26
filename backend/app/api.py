"""HTTP API. Every mutating route checks role, store, session state and writes an audit record."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import sqlite3
import threading
from datetime import date
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import imaging, sales, services
from .config import settings
from .db import audit, get_db, row, rows, transaction, utcnow
from .detector import detector
from .security import can_access_store, current_user, ensure_not_self_approval, require_manager

router = APIRouter(prefix="/api")
_inference_lock = threading.Lock()
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _user_out(u: dict) -> dict:
    return {k: u[k] for k in ("id", "username", "display_name", "role", "store_id", "cabinet_id")}


# ================================================================= operator

@router.get("/auth/me")
def me(user: dict = Depends(current_user)):
    return _user_out(user)


# ================================================================= system

@router.get("/status")
def status(user: dict = Depends(current_user)):
    return {"today": services.today(), "timezone": settings.timezone, "server_time": utcnow(),
            "test_mode": settings.test_mode, "allow_reset": settings.allow_reset, "detector": detector.status(), "allow_upload": settings.allow_upload,
            "low_confidence": detector.low_confidence}


@router.get("/products")
def products(user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return rows(conn.execute("SELECT product_id, name FROM products WHERE active = 1 ORDER BY name").fetchall())


# ================================================================= session

def _audit_date(day: str | None) -> str:
    """The business date an audit session is opened for.

    Production: always the server's business date, whatever the client sends.
    POC test mode: any valid date, so historical photos and CSVs can be replayed."""
    today = services.today()
    if day is None or day == today:
        return today
    if not settings.test_mode:
        raise HTTPException(403, {"message": "Only today's inventory audit can be opened.", "code": "not_business_date",
                                  "today": today})
    if not DATE_RE.match(day):
        raise HTTPException(422, "Invalid date.")
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, "Invalid date.")
    return day


def _session_on(conn: sqlite3.Connection, user: dict, day: str) -> dict | None:
    return row(conn.execute(
        "SELECT * FROM sessions WHERE store_id = ? AND cabinet_id = ? AND business_date = ?",
        (user["store_id"], user["cabinet_id"], day)).fetchone())


@router.get("/session/today")
def get_today(day: str | None = Query(None, alias="date"), user: dict = Depends(current_user),
              conn: sqlite3.Connection = Depends(get_db)):
    day = _audit_date(day)
    services.sweep_overdue_sessions(conn, None if user["role"] == "admin" else user["store_id"], services.today())
    s = _session_on(conn, user, day)
    return {"business_date": day, "state": services.session_state(conn, s) if s else None}


@router.post("/session/today")
def start_today(day: str | None = Query(None, alias="date"), user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    day = _audit_date(day)
    with transaction(conn):
        s = _session_on(conn, user, day)
        if s is None:
            cur = conn.execute(
                "INSERT INTO sessions (store_id, cabinet_id, business_date, created_by, created_at) VALUES (?,?,?,?,?)",
                (user["store_id"], user["cabinet_id"], day, user["id"], utcnow()))
            audit(conn, user["id"], "session_start", "session", cur.lastrowid, business_date=day,
                  environment=settings.environment)
    s = _session_on(conn, user, day)
    return {"business_date": day, "state": services.session_state(conn, s)}


@router.post("/session/reset")
def reset_audit(day: str | None = Query(None, alias="date"), user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    """Model testing: clear the day's audit so new photos and sales can be tried.

    One audit per day is kept. Its photos, counts, adjustments, sales, reconciliation
    and alerts are deleted and the day starts empty. Other days are untouched. The
    append-only audit log keeps a record of the reset."""
    if not settings.allow_reset:
        raise HTTPException(403, "Clearing an audit is disabled.")
    day = _audit_date(day)
    files: list[str] = []
    with transaction(conn):
        s = _session_on(conn, user, day)
        if s is None:
            cur = conn.execute(
                "INSERT INTO sessions (store_id, cabinet_id, business_date, created_by, created_at) VALUES (?,?,?,?,?)",
                (user["store_id"], user["cabinet_id"], day, user["id"], utcnow()))
            audit(conn, user["id"], "session_start", "session", cur.lastrowid, business_date=day)
        else:
            sid = s["id"]
            counts: dict[str, int] = {}
            for r in conn.execute("SELECT path, annotated_path FROM images WHERE session_id = ?", (sid,)):
                files += [p for p in (r["path"], r["annotated_path"]) if p]
            captures = "SELECT id FROM captures WHERE session_id = ?"
            recs = "SELECT id FROM reconciliations WHERE session_id = ?"
            alerts = "SELECT id FROM alerts WHERE session_id = ?"
            for table, where in (
                ("alert_events", f"alert_id IN ({alerts})"), ("alerts", "session_id = ?"),
                ("reconciliation_items", f"reconciliation_id IN ({recs})"), ("reconciliations", "session_id = ?"),
                ("sales_transactions", "session_id = ?"), ("sales_imports", "session_id = ?"),
                ("adjustments", "session_id = ?"), ("corrections", f"capture_id IN ({captures})"),
                ("detections", f"capture_id IN ({captures})"), ("capture_items", f"capture_id IN ({captures})"),
                ("captures", "session_id = ?"), ("images", "session_id = ?"),
            ):
                counts[table] = conn.execute(f"DELETE FROM {table} WHERE {where}", (sid,)).rowcount
            conn.execute("UPDATE sessions SET status = 'open', reconciled_at = NULL WHERE id = ?", (sid,))
            audit(conn, user["id"], "session_reset", "session", sid, business_date=day,
                  environment=settings.environment, deleted=counts)
    for f in files:  # stored photos of the cleared audit
        path = Path(f).resolve()
        if settings.image_dir.resolve() in path.parents:
            path.unlink(missing_ok=True)
    s = _session_on(conn, user, day)
    return {"business_date": day, "state": services.session_state(conn, s)}


@router.get("/sessions/{session_id}")
def get_session_state(session_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    return {"state": services.session_state(conn, services.get_session(conn, session_id, user))}


# ================================================================= images

def _reject_image(conn: sqlite3.Connection, s: dict, user: dict, exc: imaging.ImageRejected, purpose: str,
                  sha: str | None = None) -> None:
    with transaction(conn):
        audit(conn, user["id"], "image_rejected", "session", s["id"], purpose=purpose, reason=exc.code, sha256=sha)
        if exc.code == "duplicate":
            raise_key = f"duplicate:{sha}"
            services.raise_alert(conn, s, "duplicate_image", raise_key,
                                 f"A previously submitted photo was submitted again ({purpose}).")
    raise HTTPException(422, {"message": exc.message, "code": exc.code})


def _save_image(conn: sqlite3.Connection, s: dict, user: dict, data: bytes, purpose: str, source: str,
                filename: str | None, strict: bool) -> dict:
    try:
        img = imaging.decode(data)
    except imaging.ImageRejected as exc:
        _reject_image(conn, s, user, exc, purpose)
    if settings.test_mode:
        # POC test: the same photo can be analysed again for the same step.
        same = row(conn.execute("SELECT * FROM images WHERE sha256 = ? AND session_id = ? AND purpose = ?",
                                (img.sha256, s["id"], purpose)).fetchone())
        if same:
            return {"id": same["id"], "width": same["width"], "height": same["height"], "source": same["source"],
                    "quality": json.loads(same["quality"] or "{}"), "warning": None, "reused": True}
    elif conn.execute("SELECT 1 FROM images WHERE sha256 = ?", (img.sha256,)).fetchone():
        _reject_image(conn, s, user, imaging.ImageRejected("Duplicate image detected. Retake image.", "duplicate"),
                      purpose, img.sha256)
    try:
        metrics = imaging.quality(img, strict=strict)
    except imaging.ImageRejected as exc:
        _reject_image(conn, s, user, exc, purpose, img.sha256)

    near: dict | None = None
    if purpose in ("opening", "closing"):
        candidates = conn.execute(
            """SELECT i.id, i.dhash, i.session_id, i.purpose FROM images i JOIN sessions s ON s.id = i.session_id
               WHERE s.store_id = ? AND i.purpose IN ('opening', 'closing')
                 AND NOT (i.session_id = ? AND i.purpose = ?)""",
            (s["store_id"], s["id"], purpose)).fetchall()
        for c in candidates:
            if imaging.hamming(c["dhash"], img.dhash) <= settings.near_duplicate_distance:
                near = {"image_id": c["id"], "session_id": c["session_id"], "purpose": c["purpose"]}
                break
    if near:
        metrics["near_duplicate_of"] = near

    path = imaging.store(img, s["id"], purpose)
    try:
        with transaction(conn):
            cur = conn.execute(
                """INSERT INTO images (session_id, purpose, source, original_filename, path, sha256, dhash, width,
                       height, quality, uploaded_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (s["id"], purpose, source, (filename or "")[:200], str(path), img.sha256, img.dhash,
                 img.width, img.height, json.dumps(metrics), user["id"], utcnow()))
            image_id = cur.lastrowid
            audit(conn, user["id"], "image_saved", "image", image_id, purpose=purpose, source=source,
                  sha256=img.sha256, quality=metrics)
            if near:
                services.raise_alert(conn, s, "suspicious_image", f"near:{image_id}",
                                     f"{purpose.title()} photo closely matches an earlier photo.",
                                     image_id=image_id, matched_image_id=near["image_id"])
    except sqlite3.IntegrityError:
        _reject_image(conn, s, user, imaging.ImageRejected("Duplicate image detected. Retake image.", "duplicate"),
                      purpose, img.sha256)
    return {"id": image_id, "width": img.width, "height": img.height, "source": source, "quality": metrics,
            "warning": "Photo closely matches an earlier photo." if near else None, "reused": False}


def _check_source(source: str) -> None:
    if source not in ("camera", "upload"):
        raise HTTPException(422, "Unknown image source.")
    if source == "upload" and not settings.allow_upload:
        raise HTTPException(403, "Use the camera to capture inventory.")


def _check_analysis_allowed(conn: sqlite3.Connection, s: dict, phase: str) -> None:
    """Uploading and analysing a photo creates no official record, so it is not
    tied to the business date. Workflow order still applies."""
    services.require_open(s)
    if services.confirmed_capture(conn, s["id"], phase):
        raise HTTPException(409, f"{phase.title()} inventory is already confirmed.")
    if phase == "closing" and services.confirmed_capture(conn, s["id"], "opening") is None:
        raise HTTPException(409, "Confirm opening inventory first.")


@router.post("/sessions/{session_id}/images")
async def upload_inventory_image(session_id: int, phase: Literal["opening", "closing"] = Form(...),
                                 source: str = Form(...), image: UploadFile = File(...),
                                 user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    _check_source(source)
    _check_analysis_allowed(conn, s, phase)
    data = await image.read(settings.max_upload_bytes + 1)
    return _save_image(conn, s, user, data, phase, source, image.filename, strict=True)


@router.get("/images/{image_id}")
def get_image(image_id: int, variant: Literal["original", "annotated"] = "original",
              user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    img = row(conn.execute(
        "SELECT i.*, s.store_id FROM images i JOIN sessions s ON s.id = i.session_id WHERE i.id = ?",
        (image_id,)).fetchone())
    if img is None or not can_access_store(user, img["store_id"]):
        raise HTTPException(404, "Image not found.")
    path_str = img["annotated_path"] if variant == "annotated" else img["path"]
    if not path_str:
        raise HTTPException(404, "Annotated image not available.")
    path = Path(path_str).resolve()
    if settings.image_dir.resolve() not in path.parents or not path.exists():
        raise HTTPException(404, "Image file missing.")
    return FileResponse(path, headers={"Cache-Control": "private, max-age=86400"})


# ================================================================= captures

class AnalyseIn(BaseModel):
    phase: Literal["opening", "closing"]
    image_id: int


@router.post("/sessions/{session_id}/captures")
def analyse(session_id: int, body: AnalyseIn, user: dict = Depends(current_user),
            conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    _check_analysis_allowed(conn, s, body.phase)
    img = row(conn.execute("SELECT * FROM images WHERE id = ? AND session_id = ? AND purpose = ?",
                           (body.image_id, s["id"], body.phase)).fetchone())
    if img is None:
        raise HTTPException(404, "Image not found for this step.")
    if not detector.ready:
        raise HTTPException(503, {"message": "Analysis unavailable: detection model is not loaded.",
                                  "detector": detector.status()})
    decoded = imaging.decode(Path(img["path"]).read_bytes())
    try:
        with _inference_lock:
            detections = [d.as_dict() for d in detector.detect(decoded.array)]
    except Exception as exc:
        with transaction(conn):
            audit(conn, user["id"], "analysis_failed", "image", img["id"], error=str(exc)[:300])
        raise HTTPException(502, "Analysis failed. Retake image.")

    names = services.product_names(conn)
    low_conf = detector.low_confidence
    annotated = imaging.annotate(Path(img["path"]), detections, names, low_conf)
    counts: dict[str, list[int]] = {}
    for d in detections:
        c = counts.setdefault(d["product_id"], [0, 0])
        c[0] += 1
        c[1] += d["confidence"] < low_conf
    low_total = sum(c[1] for c in counts.values())
    near = json.loads(img["quality"]).get("near_duplicate_of")

    with transaction(conn):
        _check_analysis_allowed(conn, row(conn.execute("SELECT * FROM sessions WHERE id = ?", (s["id"],)).fetchone()),
                                body.phase)
        conn.execute("UPDATE images SET annotated_path = ? WHERE id = ?", (str(annotated), img["id"]))
        conn.execute("UPDATE captures SET status = 'superseded' WHERE session_id = ? AND phase = ? AND status = 'analysed'",
                     (s["id"], body.phase))
        cur = conn.execute(
            """INSERT INTO captures (session_id, phase, image_id, status, model_name, model_sha256, ai_total,
                   low_conf_count, flagged, created_by, analysed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (s["id"], body.phase, img["id"], "analysed", detector.model_name, detector.model_sha256,
             len(detections), low_total, "near_duplicate" if near else None, user["id"], utcnow()))
        cid = cur.lastrowid
        for pid, (qty, low) in counts.items():
            conn.execute("INSERT INTO capture_items (capture_id, product_id, ai_quantity, quantity, low_conf_count) VALUES (?,?,?,?,?)",
                         (cid, pid, qty, qty, low))
        conn.executemany(
            "INSERT INTO detections (capture_id, product_id, confidence, x1, y1, x2, y2) VALUES (?,?,?,?,?,?,?)",
            [(cid, d["product_id"], d["confidence"], d["x1"], d["y1"], d["x2"], d["y2"]) for d in detections])
        audit(conn, user["id"], "capture_analysed", "capture", cid, phase=body.phase, image_id=img["id"],
              model_sha256=detector.model_sha256, ai_total=len(detections),
              counts={k: v[0] for k, v in counts.items()})
    capture = row(conn.execute("SELECT * FROM captures WHERE id = ?", (cid,)).fetchone())
    result = services.capture_view(conn, capture)
    result["detections"] = [{"product_id": d["product_id"], "name": names.get(d["product_id"], d["product_id"]),
                             "confidence": round(d["confidence"], 3),
                             "box": [round(d[k], 1) for k in ("x1", "y1", "x2", "y2")]} for d in detections]
    result["categories"] = sorted({names.get(pid, pid) for pid in counts})
    result["image_urls"] = {"original": f"/api/images/{img['id']}?variant=original",
                            "annotated": f"/api/images/{img['id']}?variant=annotated"}
    return result


def _get_capture(conn: sqlite3.Connection, capture_id: int, user: dict) -> tuple[dict, dict]:
    cap = row(conn.execute("SELECT * FROM captures WHERE id = ?", (capture_id,)).fetchone())
    if cap is None:
        raise HTTPException(404, "Inventory record not found.")
    return cap, services.get_session(conn, cap["session_id"], user)


@router.post("/captures/{capture_id}/confirm")
def confirm_capture(capture_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    cap, s = _get_capture(conn, capture_id, user)
    with transaction(conn):
        cap = row(conn.execute("SELECT * FROM captures WHERE id = ?", (capture_id,)).fetchone())
        if cap["status"] != "analysed":
            raise HTTPException(409, "This result can no longer be confirmed.")
        s = row(conn.execute("SELECT * FROM sessions WHERE id = ?", (s["id"],)).fetchone())
        _check_analysis_allowed(conn, s, cap["phase"])
        services.require_recordable(s)  # official record: business date enforced
        conn.execute("UPDATE captures SET status = 'confirmed', confirmed_by = ?, confirmed_at = ? WHERE id = ?",
                     (user["id"], utcnow(), capture_id))
        audit(conn, user["id"], "capture_confirmed", "capture", capture_id, phase=cap["phase"], ai_total=cap["ai_total"])
        if cap["low_conf_count"]:
            services.raise_alert(conn, s, "unreliable_count", f"lowconf:{capture_id}",
                                 f"{cap['phase'].title()} count has {cap['low_conf_count']} uncertain detection(s).",
                                 quantity=cap["low_conf_count"], capture_id=capture_id)
    return services.capture_view(conn, row(conn.execute("SELECT * FROM captures WHERE id = ?", (capture_id,)).fetchone()))


@router.get("/captures/{capture_id}/detections")
def capture_detections(capture_id: int, product_id: str | None = None, user: dict = Depends(current_user),
                       conn: sqlite3.Connection = Depends(get_db)):
    _get_capture(conn, capture_id, user)
    q = "SELECT product_id, confidence, x1, y1, x2, y2 FROM detections WHERE capture_id = ?"
    args: list[Any] = [capture_id]
    if product_id:
        q += " AND product_id = ?"
        args.append(product_id)
    return rows(conn.execute(q, args).fetchall())


# ================================================================= corrections

class CorrectionIn(BaseModel):
    product_id: str
    quantity: int = Field(ge=0, le=100000)
    reason: str = Field(min_length=3, max_length=300)


class DecisionIn(BaseModel):
    approve: bool
    note: str | None = Field(default=None, max_length=300)


@router.post("/captures/{capture_id}/corrections")
def request_correction(capture_id: int, body: CorrectionIn, user: dict = Depends(current_user),
                       conn: sqlite3.Connection = Depends(get_db)):
    cap, s = _get_capture(conn, capture_id, user)
    services.require_open(s)
    if cap["status"] != "confirmed":
        raise HTTPException(409, "Only confirmed inventory can be corrected.")
    if conn.execute("SELECT 1 FROM products WHERE product_id = ?", (body.product_id,)).fetchone() is None:
        raise HTTPException(422, "Unknown product.")
    with transaction(conn):
        item = row(conn.execute("SELECT * FROM capture_items WHERE capture_id = ? AND product_id = ?",
                                (capture_id, body.product_id)).fetchone())
        current = item["quantity"] if item else 0
        if current == body.quantity:
            raise HTTPException(422, "Quantity is unchanged.")
        if conn.execute("SELECT 1 FROM corrections WHERE capture_id = ? AND product_id = ? AND status = 'pending'",
                        (capture_id, body.product_id)).fetchone():
            raise HTTPException(409, "A correction for this product is already pending.")
        cur = conn.execute(
            """INSERT INTO corrections (capture_id, product_id, ai_quantity, previous_quantity, requested_quantity,
                   reason, requested_by, requested_at) VALUES (?,?,?,?,?,?,?,?)""",
            (capture_id, body.product_id, item["ai_quantity"] if item else 0, current, body.quantity,
             body.reason.strip(), user["id"], utcnow()))
        audit(conn, user["id"], "correction_requested", "correction", cur.lastrowid, capture_id=capture_id,
              product_id=body.product_id, previous=current, requested=body.quantity)
    return {"id": cur.lastrowid, "status": "pending"}


@router.post("/corrections/{correction_id}/decision")
def decide_correction(correction_id: int, body: DecisionIn, user: dict = Depends(require_manager),
                      conn: sqlite3.Connection = Depends(get_db)):
    corr = row(conn.execute("SELECT * FROM corrections WHERE id = ?", (correction_id,)).fetchone())
    if corr is None:
        raise HTTPException(404, "Correction not found.")
    cap, s = _get_capture(conn, corr["capture_id"], user)
    services.require_open(s)
    ensure_not_self_approval(user, corr["requested_by"])
    with transaction(conn):
        if row(conn.execute("SELECT status FROM corrections WHERE id = ?", (correction_id,)).fetchone())["status"] != "pending":
            raise HTTPException(409, "Already decided.")
        status = "approved" if body.approve else "rejected"
        conn.execute("UPDATE corrections SET status = ?, decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
                     (status, user["id"], utcnow(), body.note, correction_id))
        if body.approve:
            updated = conn.execute("UPDATE capture_items SET quantity = ? WHERE capture_id = ? AND product_id = ?",
                                   (corr["requested_quantity"], corr["capture_id"], corr["product_id"])).rowcount
            if not updated:
                conn.execute("INSERT INTO capture_items (capture_id, product_id, ai_quantity, quantity) VALUES (?,?,0,?)",
                             (corr["capture_id"], corr["product_id"], corr["requested_quantity"]))
        audit(conn, user["id"], f"correction_{status}", "correction", correction_id, note=body.note)
    return {"id": correction_id, "status": status}


# ================================================================= adjustments

@router.post("/sessions/{session_id}/adjustments")
async def create_adjustment(session_id: int, type: Literal["add", "wastage"] = Form(...),
                            product_id: str = Form(...), quantity: int = Form(..., ge=1, le=10000),
                            reason: str = Form(""), source: str = Form("camera"),
                            evidence: UploadFile = File(...), user: dict = Depends(current_user),
                            conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    services.require_open(s)
    services.require_recordable(s)
    _check_source(source)
    if services.confirmed_capture(conn, s["id"], "opening") is None:
        raise HTTPException(409, "Confirm opening inventory first.")
    if services.confirmed_capture(conn, s["id"], "closing"):
        raise HTTPException(409, "Closing inventory is confirmed. Adjustments are closed for today.")
    if conn.execute("SELECT 1 FROM products WHERE product_id = ? AND active = 1", (product_id,)).fetchone() is None:
        raise HTTPException(422, "Select a product.")
    reason = reason.strip()[:300]
    if type == "wastage" and not reason:
        raise HTTPException(422, "Select a reason.")
    data = await evidence.read(settings.max_upload_bytes + 1)
    image = _save_image(conn, s, user, data, "evidence", source, evidence.filename, strict=False)
    with transaction(conn):
        cur = conn.execute(
            """INSERT INTO adjustments (session_id, type, product_id, quantity, reason, evidence_image_id,
                   created_by, created_at) VALUES (?,?,?,?,?,?,?,?)""",
            (s["id"], type, product_id, quantity, reason or None, image["id"], user["id"], utcnow()))
        audit(conn, user["id"], "adjustment_created", "adjustment", cur.lastrowid, type=type,
              product_id=product_id, quantity=quantity, evidence_image_id=image["id"])
    return {"id": cur.lastrowid, "status": "pending"}


@router.post("/adjustments/{adjustment_id}/decision")
def decide_adjustment(adjustment_id: int, body: DecisionIn, user: dict = Depends(require_manager),
                      conn: sqlite3.Connection = Depends(get_db)):
    adj = row(conn.execute("SELECT * FROM adjustments WHERE id = ?", (adjustment_id,)).fetchone())
    if adj is None:
        raise HTTPException(404, "Adjustment not found.")
    s = services.get_session(conn, adj["session_id"], user)
    services.require_open(s)
    ensure_not_self_approval(user, adj["created_by"])
    with transaction(conn):
        if row(conn.execute("SELECT status FROM adjustments WHERE id = ?", (adjustment_id,)).fetchone())["status"] != "pending":
            raise HTTPException(409, "Already decided.")
        status = "approved" if body.approve else "rejected"
        conn.execute("UPDATE adjustments SET status = ?, decided_by = ?, decided_at = ?, decision_note = ? WHERE id = ?",
                     (status, user["id"], utcnow(), body.note, adjustment_id))
        audit(conn, user["id"], f"adjustment_{status}", "adjustment", adjustment_id, note=body.note)
    return {"id": adjustment_id, "status": status}


# ================================================================= sales

@router.post("/sessions/{session_id}/sales")
async def import_sales(session_id: int, file: UploadFile = File(...), user: dict = Depends(current_user),
                       conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    services.require_open(s)
    filename = (file.filename or "sales.csv")[:200]
    if not filename.lower().endswith(".csv"):
        raise HTTPException(422, "Select a .csv file.")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(422, "CSV file is too large.")
    sha = hashlib.sha256(data).hexdigest()
    if conn.execute("SELECT 1 FROM sales_imports WHERE session_id = ? AND sha256 = ?", (s["id"], sha)).fetchone():
        raise HTTPException(409, "This file was already imported.")
    try:
        lines = sales.parse(conn, data, s["store_id"], s["business_date"])
    except sales.SalesRejected as exc:
        with transaction(conn):
            audit(conn, user["id"], "sales_rejected", "session", s["id"], filename=filename, errors=exc.errors)
            services.raise_alert(conn, s, "invalid_sales", f"invalid_sales:{sha}",
                                 f"Sales file {filename} was rejected: {exc.errors[0]}")
        raise HTTPException(422, {"message": "Sales file rejected.", "issues": exc.errors})
    try:
        with transaction(conn):
            services.require_open(row(conn.execute("SELECT * FROM sessions WHERE id = ?", (s["id"],)).fetchone()))
            cur = conn.execute(
                """INSERT INTO sales_imports (session_id, filename, sha256, row_count, total_quantity, imported_by,
                       imported_at) VALUES (?,?,?,?,?,?,?)""",
                (s["id"], filename, sha, len(lines), sum(l.quantity for l in lines), user["id"], utcnow()))
            iid = cur.lastrowid
            conn.executemany(
                """INSERT INTO sales_transactions (import_id, session_id, store_id, transaction_id, product_id,
                       quantity, sold_at) VALUES (?,?,?,?,?,?,?)""",
                [(iid, s["id"], s["store_id"], l.transaction_id, l.product_id, l.quantity, l.sold_at) for l in lines])
            audit(conn, user["id"], "sales_imported", "sales_import", iid, filename=filename, sha256=sha,
                  rows=len(lines), total=sum(l.quantity for l in lines))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Some transactions were already imported.")
    return services.sales_view(conn, s["id"])


@router.get("/sessions/{session_id}/sales/transactions")
def sales_transactions(session_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    names = services.product_names(conn)
    items = rows(conn.execute(
        """SELECT t.transaction_id, t.product_id, t.quantity, t.sold_at, i.filename, i.source
           FROM sales_transactions t JOIN sales_imports i ON i.id = t.import_id
           WHERE t.session_id = ? ORDER BY t.sold_at, t.transaction_id""", (s["id"],)).fetchall())
    for t in items:
        t["name"] = names.get(t["product_id"], t["product_id"])
    return items


# ================================================================= reconciliation

@router.post("/sessions/{session_id}/reconcile")
def reconcile(session_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    s = services.get_session(conn, session_id, user)
    return services.reconcile(conn, s, user)


# ================================================================= dashboard

def _session_for_date(conn: sqlite3.Connection, user: dict, day: str | None) -> dict | None:
    day = day or services.today()
    if not DATE_RE.match(day):
        raise HTTPException(422, "Invalid date.")
    return _session_on(conn, user, day)


@router.get("/dashboard")
def dashboard(day: str | None = Query(None, alias="date"), user: dict = Depends(current_user),
              conn: sqlite3.Connection = Depends(get_db)):
    s = _session_for_date(conn, user, day)
    if s is None:
        return {"session": None}
    rec = services.reconciliation_view(conn, s["id"])
    if rec:
        data = {"rows": rec["rows"], "totals": rec["totals"], "reconciled_at": rec["created_at"]}
    else:
        computed = services.compute(conn, s)
        data = {"rows": computed["rows"], "totals": computed["totals"], "reconciled_at": None}
    return {
        "session": s, **data,
        "opening": services.capture_view(conn, services.confirmed_capture(conn, s["id"], "opening")),
        "closing": services.capture_view(conn, services.confirmed_capture(conn, s["id"], "closing")),
        "adjustments": services.adjustments_view(conn, s["id"]),
    }


@router.get("/dashboard/export.csv")
def export_csv(day: str | None = Query(None, alias="date"), user: dict = Depends(current_user),
               conn: sqlite3.Connection = Depends(get_db)):
    s = _session_for_date(conn, user, day)
    rec = services.reconciliation_view(conn, s["id"]) if s else None
    if rec is None:
        raise HTTPException(409, "Report is available after reconciliation.")
    def image_ref(capture_id: int) -> str:
        r = conn.execute("SELECT i.id, i.sha256 FROM captures c JOIN images i ON i.id = c.image_id WHERE c.id = ?",
                         (capture_id,)).fetchone()
        return f"image:{r['id']}:sha256:{r['sha256']}"
    opening_ref, closing_ref = image_ref(rec["opening_capture_id"]), image_ref(rec["closing_capture_id"])
    buf = io.StringIO()
    w = csv.writer(buf)
    if settings.test_mode:
        w.writerow(["# POC TEST DATA - not an official inventory record"])
    w.writerow(["business_date", "store_id", "cabinet_id", "product_id", "product_name", "opening", "restocked",
                "recorded_sales", "approved_wastage", "expected_closing", "actual_closing", "difference", "status",
                "opening_evidence", "closing_evidence", "reconciled_at"])
    for r in rec["rows"]:
        w.writerow([s["business_date"], s["store_id"], s["cabinet_id"], r["product_id"], r["name"], r["opening"],
                    r["added"], r["sold"], r["wasted"], r["expected"], r["actual"], r["difference"], r["status"],
                    opening_ref, closing_ref, rec["created_at"]])
    with transaction(conn):
        audit(conn, user["id"], "report_exported", "session", s["id"])
    prefix = "POC_TEST_" if settings.test_mode else ""
    name = f"{prefix}reconciliation_{s['store_id']}_{s['cabinet_id']}_{s['business_date']}.csv"
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


# ================================================================= alerts

def _alert_out(conn: sqlite3.Connection, a: dict, names: dict[str, str]) -> dict:
    a = dict(a)
    a["refs"] = json.loads(a["refs"] or "{}")
    a["product_name"] = names.get(a["product_id"]) if a["product_id"] else None
    a["category_label"] = services.ALERT_CATEGORIES.get(a["category"], a["category"])
    a.pop("dedupe_key", None)
    return a


@router.get("/alerts")
def list_alerts(status: Literal["active", "resolved", "all"] = "active", user: dict = Depends(current_user),
                conn: sqlite3.Connection = Depends(get_db)):
    store = None if user["role"] == "admin" else user["store_id"]
    services.sweep_overdue_sessions(conn, store, services.today())
    q, args = "SELECT * FROM alerts WHERE 1 = 1", []
    if store:
        q += " AND store_id = ?"
        args.append(store)
    if status == "active":
        q += " AND status != 'resolved'"
    elif status == "resolved":
        q += " AND status = 'resolved'"
    q += " ORDER BY (status = 'open') DESC, created_at DESC, id DESC LIMIT 500"
    names = services.product_names(conn)
    items = [_alert_out(conn, a, names) for a in rows(conn.execute(q, args).fetchall())]
    open_q = "SELECT COUNT(*) FROM alerts WHERE status = 'open'" + (" AND store_id = ?" if store else "")
    return {"alerts": items, "open_count": conn.execute(open_q, [store] if store else []).fetchone()[0]}


def _get_alert(conn: sqlite3.Connection, alert_id: int, user: dict) -> dict:
    a = row(conn.execute("SELECT * FROM alerts WHERE id = ?", (alert_id,)).fetchone())
    if a is None or not can_access_store(user, a["store_id"]):
        raise HTTPException(404, "Alert not found.")
    return a


@router.get("/alerts/{alert_id}")
def alert_detail(alert_id: int, user: dict = Depends(current_user), conn: sqlite3.Connection = Depends(get_db)):
    a = _get_alert(conn, alert_id, user)
    names = services.product_names(conn)
    out = _alert_out(conn, a, names)
    out["history"] = rows(conn.execute(
        """SELECT e.action, e.note, e.created_at, u.display_name AS user_name FROM alert_events e
           LEFT JOIN users u ON u.id = e.user_id WHERE e.alert_id = ? ORDER BY e.id""", (alert_id,)).fetchall())
    evidence: dict[str, Any] = {}
    if a["session_id"]:
        sid, pid = a["session_id"], a["product_id"]
        evidence["opening"] = services.capture_view(conn, services.confirmed_capture(conn, sid, "opening"))
        evidence["closing"] = services.capture_view(conn, services.confirmed_capture(conn, sid, "closing"))
        adjustments = services.adjustments_view(conn, sid)
        evidence["adjustments"] = [x for x in adjustments if not pid or x["product_id"] == pid]
        q = "SELECT transaction_id, product_id, quantity, sold_at FROM sales_transactions WHERE session_id = ?"
        args: list[Any] = [sid]
        if pid:
            q += " AND product_id = ?"
            args.append(pid)
        txns = rows(conn.execute(q + " ORDER BY sold_at LIMIT 200", args).fetchall())
        for t in txns:
            t["name"] = names.get(t["product_id"], t["product_id"])
        evidence["transactions"] = txns
        rec = services.reconciliation_view(conn, sid)
        evidence["reconciliation_row"] = next((r for r in rec["rows"] if r["product_id"] == pid), None) if rec and pid else None
    refs = out["refs"]
    evidence["image_ids"] = [refs[k] for k in ("image_id", "matched_image_id") if k in refs]
    out["evidence"] = evidence
    return out


class AlertActionIn(BaseModel):
    note: str | None = Field(default=None, max_length=500)


def _alert_action(alert_id: int, action: str, new_status: str, body: AlertActionIn, user: dict,
                  conn: sqlite3.Connection) -> dict:
    a = _get_alert(conn, alert_id, user)
    if a["status"] == "resolved":
        raise HTTPException(409, "Alert is already resolved.")
    if action == "acknowledged" and a["status"] == "acknowledged":
        raise HTTPException(409, "Alert is already acknowledged.")
    if action == "resolved" and not (body.note and body.note.strip()):
        raise HTTPException(422, "Add a resolution note.")
    with transaction(conn):
        now = utcnow()
        conn.execute("UPDATE alerts SET status = ?, updated_at = ? WHERE id = ?", (new_status, now, alert_id))
        conn.execute("INSERT INTO alert_events (alert_id, action, note, user_id, created_at) VALUES (?,?,?,?,?)",
                     (alert_id, action, body.note, user["id"], now))
        audit(conn, user["id"], f"alert_{action}", "alert", alert_id, note=body.note)
    return {"id": alert_id, "status": new_status}


@router.post("/alerts/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, body: AlertActionIn, user: dict = Depends(require_manager),
                      conn: sqlite3.Connection = Depends(get_db)):
    return _alert_action(alert_id, "acknowledged", "acknowledged", body, user, conn)


@router.post("/alerts/{alert_id}/resolve")
def resolve_alert(alert_id: int, body: AlertActionIn, user: dict = Depends(require_manager),
                  conn: sqlite3.Connection = Depends(get_db)):
    return _alert_action(alert_id, "resolved", "resolved", body, user, conn)
