"""Domain logic: products, alerts, session state and reconciliation."""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import HTTPException

from . import clock
from .config import settings
from .db import audit, row, rows, transaction, utcnow
from .detector import ProductDef
from .security import can_access_store

# ---------------------------------------------------------------- products

def sync_products(conn: sqlite3.Connection, products: list[ProductDef]) -> None:
    """Register the model's products. Existing product IDs keep their history."""
    unique: dict[str, ProductDef] = {}
    for p in products:  # several model classes may map to one product (head count)
        unique.setdefault(p.product_id, p)
    with transaction(conn):
        for p in unique.values():
            conn.execute(
                """INSERT INTO products (product_id, name, model_class, aliases, created_at)
                   VALUES (?,?,?,?,?)
                   ON CONFLICT(product_id) DO UPDATE SET name = excluded.name,
                       model_class = excluded.model_class, aliases = excluded.aliases, active = 1""",
                (p.product_id, p.name, p.model_class, json.dumps(p.aliases), utcnow()),
            )


def product_names(conn: sqlite3.Connection) -> dict[str, str]:
    return {r["product_id"]: r["name"] for r in conn.execute("SELECT product_id, name FROM products")}


# ---------------------------------------------------------------- alerts

ALERT_CATEGORIES = {
    "shortage": "Inventory shortage",
    "excess": "Unexpected excess",
    "missing_opening": "Missing opening inventory",
    "missing_closing": "Missing closing inventory",
    "missing_sales": "Missing sales records",
    "invalid_sales": "Invalid sales records",
    "duplicate_image": "Duplicate image",
    "suspicious_image": "Suspicious image",
    "unapproved_adjustment": "Unapproved stock adjustment",
    "unreliable_count": "Unreliable inventory count",
    "incomplete_reconciliation": "Incomplete reconciliation",
}


def raise_alert(conn: sqlite3.Connection, session: dict, category: str, key: str, message: str,
                product_id: str | None = None, quantity: int | None = None, **refs: Any) -> None:
    """Create an alert once per dedupe key. Must run inside a transaction."""
    now = utcnow()
    cur = conn.execute(
        """INSERT OR IGNORE INTO alerts (dedupe_key, store_id, cabinet_id, session_id, business_date,
               category, product_id, quantity, message, refs, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (f"{session['id']}:{key}", session["store_id"], session["cabinet_id"], session["id"],
         session["business_date"], category, product_id, quantity, message, json.dumps(refs), now, now),
    )
    if cur.rowcount:
        conn.execute("INSERT INTO alert_events (alert_id, action, created_at) VALUES (?,?,?)",
                     (cur.lastrowid, "created", now))


def sweep_overdue_sessions(conn: sqlite3.Connection, store_id: str | None, today: str) -> None:
    """Past business days that were never reconciled raise missing-input alerts.

    Not in POC test mode: historical test sessions are open by design."""
    if settings.test_mode:
        return
    query = "SELECT * FROM sessions WHERE status = 'open' AND business_date < ?"
    args: list[Any] = [today]
    if store_id:
        query += " AND store_id = ?"
        args.append(store_id)
    overdue = rows(conn.execute(query, args).fetchall())
    if not overdue:
        return
    with transaction(conn):
        for s in overdue:
            for issue in readiness(conn, s)["issues"]:
                raise_alert(conn, s, issue["category"], f"overdue:{issue['category']}", issue["message"])
            raise_alert(conn, s, "incomplete_reconciliation", "overdue:incomplete",
                        "Business day closed without reconciliation.")


# ---------------------------------------------------------------- sessions

def today() -> str:
    """Authoritative business date: the calendar date in the store timezone."""
    return clock.business_date()


def get_session(conn: sqlite3.Connection, session_id: int, user: dict) -> dict:
    s = row(conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone())
    if s is None or not can_access_store(user, s["store_id"]):
        raise HTTPException(404, "Inventory session not found.")
    return s


def require_open(s: dict) -> None:
    if s["status"] != "open":
        raise HTTPException(409, "This audit is already reconciled and locked.")


def require_recordable(s: dict) -> None:
    """Official inventory (confirmed counts, stock adjustments) is recorded only on
    the session's own business date. Image analysis does not call this.

    In POC test mode every session lives in the isolated test database, so
    historical test dates may be recorded."""
    if settings.test_mode:
        return
    current = today()
    if s["business_date"] != current:
        raise HTTPException(409, {
            "message": "This audit is for a previous business date. Reload to continue with today's audit."
            if s["business_date"] < current else "Inventory can only be recorded on its business date.",
            "code": "not_business_date", "business_date": s["business_date"], "today": current})


def confirmed_capture(conn: sqlite3.Connection, session_id: int, phase: str) -> dict | None:
    return row(conn.execute(
        "SELECT * FROM captures WHERE session_id = ? AND phase = ? AND status = 'confirmed'",
        (session_id, phase)).fetchone())


def capture_view(conn: sqlite3.Connection, capture: dict | None) -> dict | None:
    if capture is None:
        return None
    names = product_names(conn)
    items = rows(conn.execute(
        "SELECT product_id, ai_quantity, quantity, low_conf_count FROM capture_items WHERE capture_id = ? ORDER BY product_id",
        (capture["id"],)).fetchall())
    conf = {r["product_id"]: r for r in conn.execute(
        """SELECT product_id, AVG(confidence) AS avg_c, MIN(confidence) AS min_c FROM detections
           WHERE capture_id = ? GROUP BY product_id""", (capture["id"],))}
    for it in items:
        it["name"] = names.get(it["product_id"], it["product_id"])
        c = conf.get(it["product_id"])
        it["avg_confidence"] = round(c["avg_c"], 3) if c else None
        it["min_confidence"] = round(c["min_c"], 3) if c else None
    items.sort(key=lambda i: i["name"].lower())
    image = row(conn.execute("SELECT id, source, width, height, created_at, annotated_path, quality FROM images WHERE id = ?",
                             (capture["image_id"],)).fetchone())
    corrections = rows(conn.execute(
        """SELECT c.*, u.display_name AS requested_by_name FROM corrections c
           JOIN users u ON u.id = c.requested_by WHERE capture_id = ? ORDER BY c.id""",
        (capture["id"],)).fetchall())
    for c in corrections:
        c["name"] = names.get(c["product_id"], c["product_id"])
    return {
        "id": capture["id"], "phase": capture["phase"], "status": capture["status"],
        "image_id": capture["image_id"],
        "image": {"id": image["id"], "source": image["source"], "width": image["width"],
                  "height": image["height"], "captured_at": image["created_at"],
                  "has_annotated": bool(image["annotated_path"]),
                  "quality": json.loads(image["quality"] or "{}")},
        "model_name": capture["model_name"],
        "analysed_at": capture["analysed_at"], "confirmed_at": capture["confirmed_at"],
        "ai_total": capture["ai_total"], "total": sum(i["quantity"] for i in items),
        "low_conf_count": capture["low_conf_count"], "flagged": capture["flagged"],
        "items": items, "corrections": corrections,
    }


def latest_capture(conn: sqlite3.Connection, session_id: int, phase: str) -> dict | None:
    return row(conn.execute(
        """SELECT * FROM captures WHERE session_id = ? AND phase = ? AND status != 'superseded'
           ORDER BY (status = 'confirmed') DESC, id DESC LIMIT 1""",
        (session_id, phase)).fetchone())


def adjustments_view(conn: sqlite3.Connection, session_id: int) -> list[dict]:
    names = product_names(conn)
    items = rows(conn.execute(
        """SELECT a.id, a.type, a.product_id, a.quantity, a.reason, a.evidence_image_id, a.status,
                  a.created_by, a.created_at, a.decided_at, a.decision_note,
                  u.display_name AS created_by_name, d.display_name AS decided_by_name
           FROM adjustments a JOIN users u ON u.id = a.created_by
           LEFT JOIN users d ON d.id = a.decided_by
           WHERE a.session_id = ? ORDER BY a.id DESC""", (session_id,)).fetchall())
    for a in items:
        a["name"] = names.get(a["product_id"], a["product_id"])
    return items


def sales_view(conn: sqlite3.Connection, session_id: int) -> dict:
    imports = rows(conn.execute(
        """SELECT i.id, i.filename, i.row_count, i.total_quantity, i.source, i.imported_at,
                  u.display_name AS imported_by_name
           FROM sales_imports i JOIN users u ON u.id = i.imported_by
           WHERE i.session_id = ? ORDER BY i.id""", (session_id,)).fetchall())
    names = product_names(conn)
    by_product = rows(conn.execute(
        """SELECT product_id, SUM(quantity) AS quantity, COUNT(DISTINCT transaction_id) AS transactions
           FROM sales_transactions WHERE session_id = ? GROUP BY product_id""", (session_id,)).fetchall())
    for p in by_product:
        p["name"] = names.get(p["product_id"], p["product_id"])
    by_product.sort(key=lambda p: (-p["quantity"], p["name"]))
    return {
        "imported": bool(imports),
        "imports": imports,
        "total_quantity": sum(i["total_quantity"] for i in imports) if imports else None,
        "transactions": conn.execute(
            "SELECT COUNT(DISTINCT transaction_id) FROM sales_transactions WHERE session_id = ?",
            (session_id,)).fetchone()[0],
        "by_product": by_product,
    }


def readiness(conn: sqlite3.Connection, s: dict) -> dict:
    issues: list[dict] = []
    if confirmed_capture(conn, s["id"], "opening") is None:
        issues.append({"category": "missing_opening", "message": "Opening inventory is not confirmed."})
    if confirmed_capture(conn, s["id"], "closing") is None:
        issues.append({"category": "missing_closing", "message": "Closing inventory is not confirmed."})
    if conn.execute("SELECT 1 FROM sales_imports WHERE session_id = ?", (s["id"],)).fetchone() is None:
        issues.append({"category": "missing_sales", "message": "Sales records are not imported."})
    pending_adj = conn.execute(
        "SELECT COUNT(*) FROM adjustments WHERE session_id = ? AND status = 'pending'", (s["id"],)).fetchone()[0]
    if pending_adj:
        issues.append({"category": "unapproved_adjustment",
                       "message": f"{pending_adj} stock adjustment(s) awaiting approval."})
    pending_corr = conn.execute(
        """SELECT COUNT(*) FROM corrections c JOIN captures k ON k.id = c.capture_id
           WHERE k.session_id = ? AND c.status = 'pending'""", (s["id"],)).fetchone()[0]
    if pending_corr:
        issues.append({"category": "unreliable_count",
                       "message": f"{pending_corr} count correction(s) awaiting approval."})
    return {"ready": not issues and s["status"] == "open", "issues": issues}


def session_state(conn: sqlite3.Connection, s: dict) -> dict:
    opening = capture_view(conn, latest_capture(conn, s["id"], "opening"))
    closing = capture_view(conn, latest_capture(conn, s["id"], "closing"))
    adjustments = adjustments_view(conn, s["id"])
    sales = sales_view(conn, s["id"])
    recon = reconciliation_view(conn, s["id"])
    opening_done = bool(opening and opening["status"] == "confirmed")
    closing_done = bool(closing and closing["status"] == "confirmed")
    pending_adj = any(a["status"] == "pending" for a in adjustments)

    def stage(done: bool, active: bool) -> str:
        return "complete" if done else ("active" if active else "waiting")

    return {
        "session": s,
        "stages": {
            "opening": stage(opening_done, True),
            "operations": stage(closing_done and not pending_adj, opening_done),
            "closing": stage(closing_done, opening_done),
            "reconciliation": stage(s["status"] == "reconciled", opening_done and closing_done),
        },
        "opening": opening, "closing": closing, "adjustments": adjustments, "sales": sales,
        "readiness": readiness(conn, s), "reconciliation": recon,
    }


# ---------------------------------------------------------------- reconciliation

def _effective(conn: sqlite3.Connection, capture: dict | None) -> tuple[dict[str, int], dict[str, int]] | None:
    if capture is None:
        return None
    items = conn.execute("SELECT product_id, quantity, low_conf_count FROM capture_items WHERE capture_id = ?",
                         (capture["id"],)).fetchall()
    return ({r["product_id"]: r["quantity"] for r in items},
            {r["product_id"]: r["low_conf_count"] for r in items})


def compute(conn: sqlite3.Connection, s: dict) -> dict:
    """Per-product reconciliation. Missing inputs stay None, never zero.

    expected = opening + approved additions - recorded sales - approved wastage
    difference = actual closing - expected, evaluated per product so a shortage
    in one product is never offset by an excess in another.
    """
    sid = s["id"]
    opening_cap = confirmed_capture(conn, sid, "opening")
    closing_cap = confirmed_capture(conn, sid, "closing")
    opening = _effective(conn, opening_cap)
    closing = _effective(conn, closing_cap)
    sales_known = conn.execute("SELECT 1 FROM sales_imports WHERE session_id = ?", (sid,)).fetchone() is not None
    sold = {r[0]: r[1] for r in conn.execute(
        "SELECT product_id, SUM(quantity) FROM sales_transactions WHERE session_id = ? GROUP BY product_id", (sid,))}
    added: dict[str, int] = {}
    wasted: dict[str, int] = {}
    for r in conn.execute("""SELECT type, product_id, SUM(quantity) FROM adjustments
                             WHERE session_id = ? AND status = 'approved' GROUP BY type, product_id""", (sid,)):
        (added if r[0] == "add" else wasted)[r[1]] = r[2]
    pending_corr = {r[0] for r in conn.execute(
        """SELECT c.product_id FROM corrections c JOIN captures k ON k.id = c.capture_id
           WHERE k.session_id = ? AND c.status = 'pending'""", (sid,))}
    flagged = bool((opening_cap and opening_cap["flagged"]) or (closing_cap and closing_cap["flagged"]))

    product_ids = set(sold) | set(added) | set(wasted)
    for counts in (opening, closing):
        if counts:
            product_ids |= set(counts[0])
    names = product_names(conn)
    result_rows = []
    for pid in product_ids:
        o = opening[0].get(pid, 0) if opening else None
        a = added.get(pid, 0)
        w = wasted.get(pid, 0)
        sd = sold.get(pid, 0) if sales_known else None
        expected = o + a - sd - w if (o is not None and sd is not None) else None
        actual = closing[0].get(pid, 0) if closing else None
        diff = actual - expected if (expected is not None and actual is not None) else None
        uncertain = (pid in pending_corr or flagged
                     or (opening and opening[1].get(pid, 0) > 0) or (closing and closing[1].get(pid, 0) > 0))
        if diff is None:
            status = "Incomplete"
        elif diff == 0:
            status = "Matched"
        elif uncertain:
            status = "Verification Required"
        else:
            status = "Shortage" if diff < 0 else "Excess"
        result_rows.append({"product_id": pid, "name": names.get(pid, pid), "opening": o, "added": a,
                            "sold": sd, "wasted": w, "expected": expected, "actual": actual,
                            "difference": diff, "status": status})
    result_rows.sort(key=lambda r: r["name"].lower())

    def total(key: str) -> int | None:
        values = [r[key] for r in result_rows]
        return None if any(v is None for v in values) else sum(values)

    diffs = [r["difference"] for r in result_rows if r["difference"] is not None]
    complete = opening is not None and closing is not None and sales_known
    totals = {
        "opening": sum(opening[0].values()) if opening else None,
        "added": sum(added.values()) if opening else None,
        "sold": sum(sold.values()) if sales_known else None,
        "wasted": sum(wasted.values()) if opening else None,
        "expected": total("expected") if opening and sales_known else None,
        "closing": sum(closing[0].values()) if closing else None,
        "shortage_units": sum(-d for d in diffs if d < 0) if complete else None,
        "excess_units": sum(d for d in diffs if d > 0) if complete else None,
    }
    return {"rows": result_rows, "totals": totals,
            "opening_capture_id": opening_cap["id"] if opening_cap else None,
            "closing_capture_id": closing_cap["id"] if closing_cap else None}


def reconcile(conn: sqlite3.Connection, s: dict, user: dict) -> dict:
    with transaction(conn):
        s = row(conn.execute("SELECT * FROM sessions WHERE id = ?", (s["id"],)).fetchone())
        require_open(s)
        check = readiness(conn, s)
        if not check["ready"]:
            for issue in check["issues"]:
                raise_alert(conn, s, issue["category"], f"blocked:{issue['category']}", issue["message"])
            audit(conn, user["id"], "reconcile_blocked", "session", s["id"], issues=check["issues"])
            # Commit the alerts, then report the problem.
            blocked = check["issues"]
        else:
            blocked = None
            result = compute(conn, s)
            now = utcnow()
            cur = conn.execute(
                """INSERT INTO reconciliations (session_id, opening_capture_id, closing_capture_id, totals,
                       created_by, created_at) VALUES (?,?,?,?,?,?)""",
                (s["id"], result["opening_capture_id"], result["closing_capture_id"],
                 json.dumps(result["totals"]), user["id"], now))
            rid = cur.lastrowid
            for r in result["rows"]:
                conn.execute(
                    """INSERT INTO reconciliation_items (reconciliation_id, product_id, opening, added, sold,
                           wasted, expected, actual, difference, status) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                    (rid, r["product_id"], r["opening"], r["added"], r["sold"], r["wasted"],
                     r["expected"], r["actual"], r["difference"], r["status"]))
                refs = {"opening_capture_id": result["opening_capture_id"],
                        "closing_capture_id": result["closing_capture_id"]}
                d = r["difference"]
                if r["status"] == "Shortage":
                    raise_alert(conn, s, "shortage", f"shortage:{r['product_id']}",
                                f"{r['name']}: {-d} unit(s) unaccounted for.", r["product_id"], d, **refs)
                elif r["status"] == "Excess":
                    raise_alert(conn, s, "excess", f"excess:{r['product_id']}",
                                f"{r['name']}: {d} more unit(s) than expected.", r["product_id"], d, **refs)
                elif r["status"] == "Verification Required":
                    raise_alert(conn, s, "unreliable_count", f"verify:{r['product_id']}",
                                f"{r['name']}: difference of {d} needs count verification.",
                                r["product_id"], d, **refs)
            conn.execute("UPDATE sessions SET status = 'reconciled', reconciled_at = ? WHERE id = ?", (now, s["id"]))
            audit(conn, user["id"], "reconcile", "session", s["id"], reconciliation_id=rid, totals=result["totals"])
    if blocked:
        raise HTTPException(409, {"message": "Reconciliation needs all inputs.", "issues": blocked})
    return reconciliation_view(conn, s["id"])


def reconciliation_view(conn: sqlite3.Connection, session_id: int) -> dict | None:
    rec = row(conn.execute("SELECT * FROM reconciliations WHERE session_id = ?", (session_id,)).fetchone())
    if rec is None:
        return None
    names = product_names(conn)
    items = rows(conn.execute("SELECT * FROM reconciliation_items WHERE reconciliation_id = ?",
                              (rec["id"],)).fetchall())
    for it in items:
        it["name"] = names.get(it["product_id"], it["product_id"])
        it.pop("reconciliation_id", None)
    items.sort(key=lambda r: r["name"].lower())
    counts: dict[str, int] = {}
    for it in items:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    return {"id": rec["id"], "created_at": rec["created_at"], "totals": json.loads(rec["totals"]),
            "rows": items, "status_counts": counts,
            "opening_capture_id": rec["opening_capture_id"], "closing_capture_id": rec["closing_capture_id"]}
