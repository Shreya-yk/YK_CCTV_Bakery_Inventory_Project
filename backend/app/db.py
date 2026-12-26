"""SQLite storage. Plain sqlite3 keeps the POC dependency-free."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from typing import Any, Iterator

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('vendor', 'manager', 'admin')),
    store_id TEXT NOT NULL,
    cabinet_id TEXT NOT NULL,
    pw_hash TEXT NOT NULL,
    pw_salt TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    model_class TEXT UNIQUE,
    aliases TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    store_id TEXT NOT NULL,
    cabinet_id TEXT NOT NULL,
    business_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'reconciled')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    reconciled_at TEXT,
    UNIQUE (store_id, cabinet_id, business_date)
);

CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    purpose TEXT NOT NULL CHECK (purpose IN ('opening', 'closing', 'evidence')),
    source TEXT NOT NULL CHECK (source IN ('camera', 'upload')),
    original_filename TEXT,
    path TEXT NOT NULL,
    annotated_path TEXT,
    sha256 TEXT NOT NULL,
    dhash TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    quality TEXT NOT NULL DEFAULT '{}',
    uploaded_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS captures (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    phase TEXT NOT NULL CHECK (phase IN ('opening', 'closing')),
    image_id INTEGER NOT NULL REFERENCES images(id),
    status TEXT NOT NULL CHECK (status IN ('analysed', 'confirmed', 'superseded')),
    model_name TEXT NOT NULL,
    model_sha256 TEXT NOT NULL,
    ai_total INTEGER NOT NULL,
    low_conf_count INTEGER NOT NULL,
    flagged TEXT,
    created_by INTEGER NOT NULL REFERENCES users(id),
    analysed_at TEXT NOT NULL,
    confirmed_by INTEGER REFERENCES users(id),
    confirmed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_capture
    ON captures(session_id, phase) WHERE status = 'confirmed';

CREATE TABLE IF NOT EXISTS capture_items (
    capture_id INTEGER NOT NULL REFERENCES captures(id),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    ai_quantity INTEGER NOT NULL,
    quantity INTEGER NOT NULL,
    low_conf_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (capture_id, product_id)
);

CREATE TABLE IF NOT EXISTS detections (
    id INTEGER PRIMARY KEY,
    capture_id INTEGER NOT NULL REFERENCES captures(id),
    product_id TEXT NOT NULL,
    confidence REAL NOT NULL,
    x1 REAL NOT NULL, y1 REAL NOT NULL, x2 REAL NOT NULL, y2 REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    capture_id INTEGER NOT NULL REFERENCES captures(id),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    ai_quantity INTEGER NOT NULL,
    previous_quantity INTEGER NOT NULL,
    requested_quantity INTEGER NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    requested_by INTEGER NOT NULL REFERENCES users(id),
    requested_at TEXT NOT NULL,
    decided_by INTEGER REFERENCES users(id),
    decided_at TEXT,
    decision_note TEXT
);

CREATE TABLE IF NOT EXISTS adjustments (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    type TEXT NOT NULL CHECK (type IN ('add', 'wastage')),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    reason TEXT,
    evidence_image_id INTEGER NOT NULL REFERENCES images(id),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    decided_by INTEGER REFERENCES users(id),
    decided_at TEXT,
    decision_note TEXT
);

CREATE TABLE IF NOT EXISTS sales_imports (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    filename TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    row_count INTEGER NOT NULL,
    total_quantity INTEGER NOT NULL,
    source TEXT NOT NULL DEFAULT 'billing_csv',
    imported_by INTEGER NOT NULL REFERENCES users(id),
    imported_at TEXT NOT NULL,
    UNIQUE (session_id, sha256)
);

CREATE TABLE IF NOT EXISTS sales_transactions (
    id INTEGER PRIMARY KEY,
    import_id INTEGER NOT NULL REFERENCES sales_imports(id),
    session_id INTEGER NOT NULL REFERENCES sessions(id),
    store_id TEXT NOT NULL,
    transaction_id TEXT NOT NULL,
    product_id TEXT NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    sold_at TEXT NOT NULL,
    UNIQUE (store_id, transaction_id, product_id)
);

CREATE TABLE IF NOT EXISTS reconciliations (
    id INTEGER PRIMARY KEY,
    session_id INTEGER NOT NULL UNIQUE REFERENCES sessions(id),
    opening_capture_id INTEGER NOT NULL REFERENCES captures(id),
    closing_capture_id INTEGER NOT NULL REFERENCES captures(id),
    totals TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reconciliation_items (
    reconciliation_id INTEGER NOT NULL REFERENCES reconciliations(id),
    product_id TEXT NOT NULL REFERENCES products(product_id),
    opening INTEGER NOT NULL,
    added INTEGER NOT NULL,
    sold INTEGER NOT NULL,
    wasted INTEGER NOT NULL,
    expected INTEGER NOT NULL,
    actual INTEGER NOT NULL,
    difference INTEGER NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (reconciliation_id, product_id)
);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY,
    dedupe_key TEXT NOT NULL UNIQUE,
    store_id TEXT NOT NULL,
    cabinet_id TEXT NOT NULL,
    session_id INTEGER REFERENCES sessions(id),
    business_date TEXT NOT NULL,
    category TEXT NOT NULL,
    product_id TEXT,
    quantity INTEGER,
    message TEXT NOT NULL,
    refs TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'acknowledged', 'resolved')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alert_events (
    id INTEGER PRIMARY KEY,
    alert_id INTEGER NOT NULL REFERENCES alerts(id),
    action TEXT NOT NULL,
    note TEXT,
    user_id INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    action TEXT NOT NULL,
    entity TEXT NOT NULL,
    entity_id TEXT,
    details TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

-- Audit records are append-only.
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit log is append-only'); END;

-- Confirmed inventory is locked: only an approved correction may change quantity.
CREATE TRIGGER IF NOT EXISTS confirmed_capture_locked BEFORE UPDATE ON captures
WHEN OLD.status = 'confirmed'
BEGIN SELECT RAISE(ABORT, 'confirmed inventory is locked'); END;
CREATE TRIGGER IF NOT EXISTS capture_ai_quantity_immutable BEFORE UPDATE OF ai_quantity ON capture_items
BEGIN SELECT RAISE(ABORT, 'AI quantity is immutable'); END;
"""


def utcnow() -> str:
    """Server-generated timestamp, UTC, ISO 8601."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def connect() -> sqlite3.Connection:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=15, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 15000")
    return conn


# Production: one photo can be submitted once. Databases created before this
# index existed already enforce the same rule with an inline UNIQUE constraint.
PRODUCTION_SCHEMA = "CREATE UNIQUE INDEX IF NOT EXISTS images_sha256_unique ON images(sha256);"
# POC test: the same photo may be analysed repeatedly and reused across test sessions.
TEST_SCHEMA = "CREATE INDEX IF NOT EXISTS images_sha256 ON images(sha256);"


class EnvironmentMismatch(RuntimeError):
    pass


def _stamp_environment(conn: sqlite3.Connection) -> None:
    """Each database belongs to one environment. A test server never opens a
    production database and vice versa."""
    found = conn.execute("SELECT value FROM app_meta WHERE key = 'environment'").fetchone()
    stamp = found[0] if found else None
    if stamp is None:
        # Databases from before the stamp existed hold operational data.
        has_data = conn.execute("SELECT 1 FROM sessions LIMIT 1").fetchone() is not None
        stamp = "production" if has_data else settings.environment
        conn.execute("INSERT INTO app_meta (key, value) VALUES ('environment', ?)", (stamp,))
    if stamp != settings.environment:
        raise EnvironmentMismatch(
            f"{settings.db_path} is a {stamp} database; refusing to open it in {settings.environment} mode. "
            "Use a separate BAKERY_DATA_DIR for POC testing.")


def init_db() -> None:
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        _stamp_environment(conn)
        conn.executescript(TEST_SCHEMA if settings.test_mode else PRODUCTION_SCHEMA)
    finally:
        conn.close()


def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


class transaction:
    """BEGIN IMMEDIATE ... COMMIT/ROLLBACK. Serialises writers so checks and
    inserts happen atomically."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self) -> sqlite3.Connection:
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")


def row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None


def rows(rs: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rs]


def audit(conn: sqlite3.Connection, user_id: int | None, action: str, entity: str,
          entity_id: Any = None, **details: Any) -> None:
    conn.execute(
        "INSERT INTO audit_log (user_id, action, entity, entity_id, details, created_at) VALUES (?,?,?,?,?,?)",
        (user_id, action, entity, None if entity_id is None else str(entity_id),
         json.dumps(details, default=str), utcnow()),
    )
