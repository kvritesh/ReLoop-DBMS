"""Events: searchable list, detail page with demand / impact, lifecycle changes."""
from __future__ import annotations

import pymysql
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from .. import db

bp = Blueprint("events", __name__, url_prefix="/events")


@bp.route("/")
def index():
    q = request.args.get("q", "").strip()
    status = request.args.get("status", "")
    dept = request.args.get("dept", "")
    etype = request.args.get("type", "")
    where, args = ["1 = 1"], []
    if q:
        where.append("(title LIKE %s OR venue_name LIKE %s OR organizer LIKE %s)")
        args += [f"%{q}%"] * 3
    if status:
        where.append("status = %s")
        args.append(status)
    if dept:
        where.append("dept_code = %s")
        args.append(dept)
    if etype:
        where.append("event_type = %s")
        args.append(etype)
    rows = db.query(f"SELECT * FROM v_event_overview WHERE {' AND '.join(where)} "
                    "ORDER BY (end_date < CURRENT_DATE), "
                    "CASE WHEN end_date >= CURRENT_DATE THEN start_date END ASC, start_date DESC", args)
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM events GROUP BY status")}
    depts = db.query("SELECT dept_code FROM departments ORDER BY dept_code")
    return render_template("events/list.html", rows=rows, counts=counts, depts=depts,
                           filters={"q": q, "status": status, "dept": dept, "type": etype})


@bp.route("/<int:item_id>")
def detail(item_id):
    event = db.query("SELECT * FROM v_event_overview WHERE event_id = %s", (item_id,), one=True)
    if not event:
        abort(404)
    info = db.query("""SELECT e.description, e.created_at, v.building, v.capacity, v.is_outdoor, m.email, m.phone
                         FROM events e JOIN venues v ON v.venue_id = e.venue_id
                         JOIN members m ON m.member_id = e.organizer_id WHERE e.event_id = %s""", (item_id,), one=True)
    requests = db.query("""SELECT rq.*, m.full_name AS requester,
                                  (SELECT COUNT(*) FROM request_items ri WHERE ri.request_id = rq.request_id) AS line_count,
                                  (SELECT COALESCE(SUM(qty_requested),0) FROM request_items ri
                                    WHERE ri.request_id = rq.request_id) AS qty
                             FROM requests rq JOIN members m ON m.member_id = rq.requested_by
                            WHERE rq.event_id = %s ORDER BY rq.request_id""", (item_id,))
    lines = db.query("""
        SELECT r.resource_name, r.resource_id,
               SUM(ri.qty_requested)                                          AS requested,
               (SELECT COUNT(*) FROM allocations a JOIN requests q2 ON q2.request_id = a.request_id
                  JOIN resource_units ua ON ua.unit_id = a.unit_id
                 WHERE q2.event_id = %s AND ua.resource_id = r.resource_id
                   AND a.status IN ('RESERVED','CHECKED_OUT','RETURNED'))     AS allocated,
               (SELECT COUNT(*) FROM allocations a JOIN requests q2 ON q2.request_id = a.request_id
                  JOIN resource_units ua ON ua.unit_id = a.unit_id
                 WHERE q2.event_id = %s AND ua.resource_id = r.resource_id AND a.status = 'RETURNED') AS returned,
               (SELECT COUNT(*) FROM allocations a JOIN requests q2 ON q2.request_id = a.request_id
                  JOIN resource_units ua ON ua.unit_id = a.unit_id
                 WHERE q2.event_id = %s AND ua.resource_id = r.resource_id
                   AND a.return_condition = 'DAMAGED')                         AS damaged
          FROM requests rq
          JOIN request_items ri ON ri.request_id = rq.request_id
          JOIN resources r ON r.resource_id = ri.resource_id
         WHERE rq.event_id = %s AND rq.status IN ('PENDING','APPROVED','FULFILLED')
         GROUP BY r.resource_id, r.resource_name ORDER BY r.resource_name""",
                     (item_id, item_id, item_id, item_id))
    impact = db.query("""SELECT COUNT(*) AS reuses, COALESCE(SUM(r.waste_per_use_kg),0) AS waste,
                                COALESCE(SUM(r.single_use_cost),0) AS cost,
                                COUNT(DISTINCT u.owner_dept_id) AS owner_depts,
                                SUM(u.owner_dept_id <> e.dept_id) AS borrowed_units
                           FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
                           JOIN events e ON e.event_id = rq.event_id
                           JOIN resource_units u ON u.unit_id = a.unit_id
                           JOIN resources r ON r.resource_id = u.resource_id
                          WHERE rq.event_id = %s AND a.status IN ('RETURNED','CHECKED_OUT')""",
                       (item_id,), one=True)
    return render_template("events/detail.html", e=event, info=info, requests=requests, lines=lines, impact=impact)


@bp.route("/<int:item_id>/status", methods=["POST"])
def set_status(item_id):
    new_status = request.form.get("status")
    if new_status not in ("PLANNED", "ONGOING", "COMPLETED", "CANCELLED"):
        abort(400)
    try:
        db.execute("UPDATE events SET status = %s WHERE event_id = %s", (new_status, item_id))
        db.commit()
        msg = f"Event marked {new_status.lower()}."
        if new_status == "CANCELLED":
            msg += " Open requests were cancelled and reserved units released (trigger trg_events_after_update)."
        flash(msg, "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
    return redirect(url_for("events.detail", item_id=item_id))
