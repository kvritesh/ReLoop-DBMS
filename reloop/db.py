"""Thin database layer: one PyMySQL connection per request, plain SQL everywhere.

Every query in ReLoop is a visible, parameterised SQL string (no ORM), so each
screen can be traced back to the exact SQL that produced it.
"""
from __future__ import annotations

import re

import pymysql
from flask import current_app, g


def get_db() -> pymysql.connections.Connection:
    if "db" not in g:
        cfg = current_app.config
        g.db = pymysql.connect(
            host=cfg["DB_HOST"], port=cfg["DB_PORT"], user=cfg["DB_USER"],
            password=cfg["DB_PASSWORD"], database=cfg["DB_NAME"], charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor, autocommit=False, connect_timeout=5,
        )
    return g.db


def close_db(_exc=None) -> None:
    db = g.pop("db", None)
    if db is not None:
        try:
            db.rollback()  # discard anything not explicitly committed
        finally:
            db.close()


def query(sql: str, args=None, one: bool = False):
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        rows = cur.fetchall()
    if one:
        return rows[0] if rows else None
    return rows


def scalar(sql: str, args=None):
    row = query(sql, args, one=True)
    return next(iter(row.values())) if row else None


def execute(sql: str, args=None) -> int:
    """Run a write statement; returns lastrowid for INSERTs, else affected rows."""
    with get_db().cursor() as cur:
        cur.execute(sql, args)
        return cur.lastrowid or cur.rowcount


def commit() -> None:
    get_db().commit()


def rollback() -> None:
    get_db().rollback()


def call_auto_allocate(request_id: int) -> int:
    """CALL the stored procedure and read its OUT parameter."""
    with get_db().cursor() as cur:
        cur.execute("CALL sp_auto_allocate(%s, @allocated)", (request_id,))
        cur.execute("SELECT @allocated AS allocated")
        return int(cur.fetchone()["allocated"] or 0)


def run_readonly(sql: str, limit: int = 500):
    """Execute a SELECT inside a READ ONLY transaction (used by the SQL Lab)."""
    db = get_db()
    with db.cursor() as cur:
        cur.execute("START TRANSACTION READ ONLY")
        try:
            cur.execute(sql)
            columns = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchmany(limit + 1)
        finally:
            db.rollback()
    truncated = len(rows) > limit
    return columns, rows[:limit], truncated


CHECK_MESSAGES = {
    "ck_event_dates": "End date must be on or after the start date.",
    "ck_event_duration": "An event can last at most 15 days.",
    "ck_event_attendance": "Expected attendance must be between 1 and 20,000.",
    "ck_dept_code": "Department code must be 2-10 capital letters (e.g. CSE).",
    "ck_member_email": "Please enter a valid e-mail address.",
    "ck_member_phone": "Phone number may contain only digits, spaces, + and - (7-15 characters).",
    "ck_venue_capacity": "Venue capacity must be between 1 and 20,000.",
    "ck_resource_value": "Unit value cannot be negative.",
    "ck_resource_single": "Single-use cost cannot be negative.",
    "ck_resource_waste": "Waste per use cannot be negative.",
    "ck_item_qty": "Quantity must be between 1 and 500.",
    "ck_maint_cost": "Repair cost cannot be negative.",
    "ck_maint_dates": "Resolved date cannot be before the reported date.",
}

REFERENCE_HINTS = {
    "fk_members_dept": "members", "fk_events_dept": "events", "fk_events_organizer": "events",
    "fk_events_venue": "events", "fk_resources_category": "resources", "fk_units_resource": "physical units",
    "fk_units_owner": "physical units", "fk_requests_event": "resource requests",
    "fk_requests_requester": "resource requests", "fk_requests_reviewer": "resource requests",
    "fk_items_resource": "request lines", "fk_alloc_unit": "allocations", "fk_maint_unit": "maintenance tickets",
}


def friendly_error(exc: Exception) -> str:
    """Translate MySQL error codes into messages a user (and examiner) understands.
    The constraint or trigger responsible is always named."""
    code = exc.args[0] if exc.args else None
    msg = str(exc.args[1]) if len(exc.args) > 1 else str(exc)
    if code == 1644:  # SIGNAL SQLSTATE '45000' raised by a trigger / procedure
        return f"Blocked by database rule: {msg}"
    if code == 1062:
        m = re.search(r"Duplicate entry '(.*)' for key '(.*)'", msg)
        if m:
            return f"'{m.group(1)}' already exists (UNIQUE constraint {m.group(2).split('.')[-1]})."
        return "That value already exists (UNIQUE constraint)."
    if code == 1451:
        m = re.search(r"CONSTRAINT `(\w+)`", msg)
        what = REFERENCE_HINTS.get(m.group(1), "other records") if m else "other records"
        name = f" ({m.group(1)})" if m else ""
        return (f"Cannot delete: this record is still referenced by {what}{name}. "
                "Remove or reassign those first, or cancel/retire it instead.")
    if code == 1452:
        return "The selected related record does not exist (FOREIGN KEY constraint)."
    if code == 3819:
        m = re.search(r"Check constraint '(\w+)'", msg)
        name = m.group(1) if m else "?"
        return f"{CHECK_MESSAGES.get(name, 'A CHECK constraint was violated.')} (CHECK {name})"
    if code == 1048:
        return f"Missing required value: {msg} (NOT NULL constraint)."
    if code in (1265, 1292, 1366):
        return f"Invalid value: {msg}"
    if code in (2003, 1045, 1049):
        return f"Cannot connect to MySQL: {msg}"
    return f"Database error {code}: {msg}"
