"""Billing CSV validation. A file is accepted whole or rejected whole."""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

from .clock import to_store_local

COLUMN_ALIASES = {
    "transaction_id": ("transaction_id", "txn_id", "bill_no", "bill_number", "invoice_no", "invoice_number", "receipt_no"),
    "timestamp": ("timestamp", "datetime", "date_time", "sold_at", "sale_time", "bill_time"),
    "product_id": ("product_id", "sku", "product_code", "item_code"),
    "product_name": ("product_name", "product", "item", "item_name"),
    "quantity": ("quantity", "qty", "units"),
    "store_id": ("store_id", "store", "store_code"),
}
TIMESTAMP_FORMATS = ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M",
                     "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M")
MAX_ERRORS = 5


@dataclass
class SaleLine:
    transaction_id: str
    product_id: str
    quantity: int
    sold_at: str


class SalesRejected(Exception):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _parse_time(value: str) -> datetime | None:
    """Billing time in store-local time. Times with an offset (e.g. ...Z) are
    converted to the store timezone; times without one are already local."""
    value = value.strip()
    try:
        return to_store_local(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        pass
    for fmt in TIMESTAMP_FORMATS:
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def product_lookup(conn: sqlite3.Connection) -> dict[str, str]:
    """Product ID / name / alias -> product ID. An alias of "*" maps every
    billing line to that product (head-count mode)."""
    lookup: dict[str, str] = {}
    for r in conn.execute("SELECT product_id, name, aliases FROM products WHERE active = 1"):
        for key in [r["product_id"], r["name"], *json.loads(r["aliases"] or "[]")]:
            lookup[key.strip().lower()] = r["product_id"]
    return lookup


def parse(conn: sqlite3.Connection, data: bytes, store_id: str, business_date: str) -> list[SaleLine]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SalesRejected(["File is not a UTF-8 CSV."])
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise SalesRejected(["CSV has no header row."])
    headers = {h.strip().lower(): h for h in reader.fieldnames if h}
    columns: dict[str, str] = {}
    for field, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in headers:
                columns[field] = headers[alias]
                break
    missing = [f for f in ("transaction_id", "timestamp", "quantity") if f not in columns]
    if "product_id" not in columns and "product_name" not in columns:
        missing.append("product_id or product_name")
    if missing:
        raise SalesRejected([f"Missing column: {', '.join(missing)}."])

    lookup = product_lookup(conn)
    if not lookup:
        raise SalesRejected(["No products are registered yet. The detection model must be loaded first."])
    wildcard = lookup.get("*")
    errors: list[str] = []
    lines: list[SaleLine] = []
    seen: set[tuple[str, str]] = set()
    for n, rec in enumerate(reader, start=2):
        if not any((v or "").strip() for v in rec.values()):
            continue
        get = lambda f: (rec.get(columns[f]) or "").strip() if f in columns else ""
        txn = get("transaction_id")
        if not txn:
            errors.append(f"Row {n}: transaction ID is empty.")
        if "store_id" in columns and get("store_id") and get("store_id") != store_id:
            errors.append(f"Row {n}: belongs to store {get('store_id')}.")
        product_key = get("product_id") or get("product_name")
        pid = lookup.get(product_key.lower()) or (wildcard if product_key else None)
        if pid is None:
            errors.append(f"Row {n}: unknown product '{product_key}'.")
        qty_raw = get("quantity")
        qty = int(qty_raw) if (qty_raw.isascii() and qty_raw.isdigit()) else 0
        if qty <= 0:
            errors.append(f"Row {n}: quantity '{qty_raw}' must be a whole number above 0.")
        sold = _parse_time(get("timestamp"))
        if sold is None:
            errors.append(f"Row {n}: unreadable timestamp.")
        elif sold.date().isoformat() != business_date:
            errors.append(f"Row {n}: sale dated {sold.date().isoformat()}, not {business_date}.")
        if txn and pid:
            if (txn, product_key.lower()) in seen:
                errors.append(f"Row {n}: duplicate transaction {txn}.")
            seen.add((txn, product_key.lower()))
        if len(errors) >= MAX_ERRORS:
            break
        if txn and pid and qty > 0 and sold is not None:
            lines.append(SaleLine(txn, pid, qty, sold.isoformat(timespec="seconds")))
    if errors:
        raise SalesRejected(errors[:MAX_ERRORS])

    # Several billing products can map to one inventory product: one line per (transaction, product).
    merged: dict[tuple[str, str], SaleLine] = {}
    for line in lines:
        key = (line.transaction_id, line.product_id)
        if key in merged:
            merged[key].quantity += line.quantity
        else:
            merged[key] = line
    lines = list(merged.values())

    # Duplicate prevention against records already imported for this store.
    for line in lines:
        hit = conn.execute(
            "SELECT 1 FROM sales_transactions WHERE store_id = ? AND transaction_id = ? AND product_id = ?",
            (store_id, line.transaction_id, line.product_id)).fetchone()
        if hit:
            errors.append(f"Transaction {line.transaction_id} was already imported.")
            if len(errors) >= MAX_ERRORS:
                break
    if errors:
        raise SalesRejected(errors)
    return lines
