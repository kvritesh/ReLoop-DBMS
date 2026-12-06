"""Inventory: resource catalogue (types) and physical units."""
from __future__ import annotations

from flask import Blueprint, abort, render_template, request

from .. import db

bp = Blueprint("inventory", __name__)


@bp.route("/resources")
def resources():
    q = request.args.get("q", "").strip()
    cat = request.args.get("category", "")
    where, args = ["1 = 1"], []
    if q:
        where.append("(resource_name LIKE %s OR sku LIKE %s)")
        args += [f"%{q}%", f"%{q}%"]
    if cat:
        where.append("category_id = %s")
        args.append(cat)
    rows = db.query(f"SELECT * FROM v_resource_inventory WHERE {' AND '.join(where)} "
                    "ORDER BY category_name, resource_name", args)
    cats = db.query("SELECT category_id, category_name FROM categories ORDER BY category_name")
    totals = db.query("""SELECT SUM(total_units) units, SUM(available_units) available, SUM(pool_value) value,
                                SUM(total_reuses) reuses FROM v_resource_inventory""", one=True)
    return render_template("resources/list.html", rows=rows, cats=cats, totals=totals,
                           filters={"q": q, "category": cat})


@bp.route("/resources/<int:item_id>")
def resource_detail(item_id):
    res = db.query("SELECT * FROM v_resource_inventory WHERE resource_id = %s", (item_id,), one=True)
    if not res:
        abort(404)
    desc = db.scalar("SELECT description FROM resources WHERE resource_id = %s", (item_id,))
    units = db.query("SELECT * FROM v_unit_status WHERE resource_id = %s ORDER BY asset_tag", (item_id,))
    demand = db.query("""
        SELECT e.event_id, e.title, e.start_date, e.end_date, rq.request_id, rq.status, ri.qty_requested,
               (SELECT COUNT(*) FROM allocations a JOIN resource_units ua ON ua.unit_id = a.unit_id
                 WHERE a.request_id = rq.request_id AND ua.resource_id = ri.resource_id
                   AND a.status IN ('RESERVED','CHECKED_OUT')) AS allocated,
               fn_available_units(ri.resource_id, e.start_date, e.end_date)                  AS free_in_window
          FROM request_items ri JOIN requests rq ON rq.request_id = ri.request_id
          JOIN events e ON e.event_id = rq.event_id
         WHERE ri.resource_id = %s AND e.end_date >= CURRENT_DATE AND rq.status IN ('PENDING','APPROVED')
         ORDER BY e.start_date""", (item_id,))
    by_owner = db.query("""SELECT owner_dept, COUNT(*) AS n FROM v_unit_status WHERE resource_id = %s
                            GROUP BY owner_dept ORDER BY n DESC""", (item_id,))
    return render_template("resources/detail.html", r=res, desc=desc, units=units, demand=demand, by_owner=by_owner)


@bp.route("/units")
def units():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    owner = request.args.get("owner", "")
    cat = request.args.get("category", "")
    where, args = ["1 = 1"], []
    if q:
        where.append("(asset_tag LIKE %s OR resource_name LIKE %s)")
        args += [f"%{q}%", f"%{q}%"]
    if status:
        where.append("live_status = %s")
        args.append(status)
    if owner:
        where.append("owner_dept = %s")
        args.append(owner)
    if cat:
        where.append("category_name = %s")
        args.append(cat)
    rows = db.query(f"SELECT * FROM v_unit_status WHERE {' AND '.join(where)} ORDER BY asset_tag", args)
    counts = {r["live_status"]: r["n"] for r in
              db.query("SELECT live_status, COUNT(*) AS n FROM v_unit_status GROUP BY live_status")}
    depts = db.query("SELECT dept_code FROM departments ORDER BY dept_code")
    cats = db.query("SELECT category_name FROM categories ORDER BY category_name")
    return render_template("resources/units.html", rows=rows, counts=counts, depts=depts, cats=cats,
                           filters={"q": q, "status": status, "owner": owner, "category": cat})


@bp.route("/units/<int:item_id>")
def unit_detail(item_id):
    unit = db.query("SELECT * FROM v_unit_status WHERE unit_id = %s", (item_id,), one=True)
    if not unit:
        abort(404)
    extra = db.query("""SELECT u.notes, r.unit_value, r.single_use_cost, r.waste_per_use_kg, d.dept_name
                          FROM resource_units u JOIN resources r ON r.resource_id = u.resource_id
                          JOIN departments d ON d.dept_id = u.owner_dept_id WHERE u.unit_id = %s""",
                      (item_id,), one=True)
    history = db.query("""
        SELECT a.*, e.event_id, e.title, e.start_date, e.end_date, d.dept_code AS borrower
          FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
          JOIN events e ON e.event_id = rq.event_id JOIN departments d ON d.dept_id = e.dept_id
         WHERE a.unit_id = %s ORDER BY e.start_date DESC, a.allocation_id DESC""", (item_id,))
    tickets = db.query("SELECT * FROM maintenance WHERE unit_id = %s ORDER BY reported_on DESC", (item_id,))
    log = db.query("""SELECT * FROM activity_log WHERE entity_type = 'unit' AND entity_id = %s
                       ORDER BY logged_at DESC, log_id DESC LIMIT 15""", (item_id,))
    return render_template("resources/unit_detail.html", u=unit, x=extra, history=history, tickets=tickets, log=log)
