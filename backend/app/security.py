"""No sign-in: every request acts as one built-in operator for the configured store and cabinet.

The operator still has a user record so every change is attributed in the audit log.
"""
from __future__ import annotations

import sqlite3
import threading
from typing import Any

from fastapi import Depends

from .config import settings
from .db import get_db, utcnow

OPERATOR_USERNAME = "operator"
_lock = threading.Lock()


def _operator(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, username, display_name, role, store_id, cabinet_id FROM users WHERE username = ?",
        (OPERATOR_USERNAME,)).fetchone()
    if row and (row["store_id"], row["cabinet_id"], row["display_name"]) == (
            settings.store_id, settings.cabinet_id, settings.operator_name):
        return dict(row)
    with _lock:
        if row is None:
            conn.execute(
                """INSERT OR IGNORE INTO users (username, display_name, role, store_id, cabinet_id, pw_hash, pw_salt, created_at)
                   VALUES (?,?,?,?,?,'','',?)""",
                (OPERATOR_USERNAME, settings.operator_name, "admin", settings.store_id, settings.cabinet_id, utcnow()))
        else:
            conn.execute("UPDATE users SET display_name = ?, store_id = ?, cabinet_id = ? WHERE username = ?",
                         (settings.operator_name, settings.store_id, settings.cabinet_id, OPERATOR_USERNAME))
    return _operator(conn)


def current_user(conn: sqlite3.Connection = Depends(get_db)) -> dict[str, Any]:
    return _operator(conn)


def require_manager(user: dict = Depends(current_user)) -> dict[str, Any]:
    return user


def can_access_store(user: dict, store_id: str) -> bool:
    return store_id == user["store_id"]


def ensure_not_self_approval(user: dict, requested_by: int) -> None:
    """Single-operator mode: no separate approver exists."""
    return None
