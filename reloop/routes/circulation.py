"""Circulation desk (pick-ups, items out, overdue) and maintenance tickets."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

import pymysql
from flask import Blueprint, flash, redirect, render_template, request, url_for

from .. import db

bp = Blueprint("circulation", __name__)


@bp.route("/circulation")
def desk():
    pickups = db.query("""
        SELECT rq.request_id, e.event_id, e.title, e.start_date, e.end_date, d.dept_code, m.full_name AS organizer,
               COUNT(*) AS units, DATEDIFF(e.start_date, CURRENT_DATE) AS days_to_go
          FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
          JOIN events e ON e.event_id = rq.event_id JOIN departments d ON d.dept_id = e.dept_id
          JOIN members m ON m.member_id = e.organizer_id
         WHERE a.status = 'RESERVED'
         GROUP BY rq.request_id, e.event_id, e.title, e.start_date, e.end_date, d.dept_code, m.full_name
         ORDER BY e.start_date""")
    out_now = db.query("""
        SELECT rq.request_id, e.event_id, e.title, e.start_date, e.end_date, d.dept_code, m.full_name AS organizer,
               m.phone, COUNT(*) AS units, MIN(a.checked_out_on) AS since,
               (e.end_date < CURRENT_DATE) AS is_overdue, DATEDIFF(CURRENT_DATE, e.end_date) AS days_late
          FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
          JOIN events e ON e.event_id = rq.event_id JOIN departments d ON d.dept_id = e.dept_id
          JOIN members m ON m.member_id = e.organizer_id
         WHERE a.status = 'CHECKED_OUT'
         GROUP BY rq.request_id, e.event_id, e.title, e.start_date, e.end_date, d.dept_code, m.full_name, m.phone
         ORDER BY is_overdue DESC, e.end_date""")
    overdue_units = db.query("""
        SELECT a.allocation_id, a.request_id, u.unit_id, u.asset_tag, r.resource_name, r.unit_value, e.title,
               e.end_date, DATEDIFF(CURRENT_DATE, e.end_date) AS days_late
          FROM allocations a JOIN resource_units u ON u.unit_id = a.unit_id
          JOIN resources r ON r.resource_id = u.resource_id
          JOIN requests rq ON rq.request_id = a.request_id JOIN events e ON e.event_id = rq.event_id
         WHERE a.status = 'CHECKED_OUT' AND e.end_date < CURRENT_DATE
         ORDER BY days_late DESC""")
    recent_returns = db.query("""
        SELECT a.returned_on, u.unit_id, u.asset_tag, r.resource_name, a.return_condition, a.return_notes, e.title
          FROM allocations a JOIN resource_units u ON u.unit_id = a.unit_id
          JOIN resources r ON r.resource_id = u.resource_id
          JOIN requests rq ON rq.request_id = a.request_id JOIN events e ON e.event_id = rq.event_id
         WHERE a.status = 'RETURNED' ORDER BY a.returned_on DESC, a.allocation_id DESC LIMIT 12""")
    return render_template("circulation/desk.html", pickups=pickups, out_now=out_now, overdue_units=overdue_units,
                           recent_returns=recent_returns)


MAINT_STATUSES = ["OPEN", "IN_PROGRESS", "RESOLVED", "WRITTEN_OFF"]


@bp.route("/maintenance")
def maintenance():
    status = request.args.get("status", "active")
    if status == "active":
        where, args = "WHERE mt.status IN ('OPEN','IN_PROGRESS')", []
    elif status in MAINT_STATUSES:
        where, args = "WHERE mt.status = %s", [status]
    else:
        where, args = "", []
    rows = db.query(f"""
        SELECT mt.*, u.asset_tag, u.condition_state, r.resource_name, r.unit_value, e.title AS event_title,
               dr.allocation_id AS from_allocation,
               DATEDIFF(COALESCE(mt.resolved_on, CURRENT_DATE), mt.reported_on) AS days_open
          FROM maintenance mt JOIN resource_units u ON u.unit_id = mt.unit_id
          JOIN resources r ON r.resource_id = u.resource_id
          LEFT JOIN damage_reports dr ON dr.maintenance_id = mt.maintenance_id
          LEFT JOIN allocations a ON a.allocation_id = dr.allocation_id
          LEFT JOIN requests rq ON rq.request_id = a.request_id
          LEFT JOIN events e ON e.event_id = rq.event_id
          {where}
         ORDER BY FIELD(mt.status,'OPEN','IN_PROGRESS','RESOLVED','WRITTEN_OFF'), mt.reported_on DESC""", args)
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM maintenance GROUP BY status")}
    stats = db.query("""SELECT COUNT(*) AS tickets, SUM(repair_cost) AS spent,
                               ROUND(AVG(CASE WHEN status = 'RESOLVED' THEN DATEDIFF(resolved_on, reported_on) END), 1)
                                   AS avg_days, MAX(repair_cost) AS max_cost
                          FROM maintenance""", one=True)
    units = db.query("""SELECT unit_id, asset_tag, resource_name FROM v_unit_status
                         WHERE live_status NOT IN ('RETIRED','IN_MAINTENANCE') ORDER BY asset_tag""")
    return render_template("maintenance/list.html", rows=rows, counts=counts, status=status, stats=stats,
                           units=units, statuses=MAINT_STATUSES, preselect=request.args.get("unit", type=int))


@bp.route("/maintenance/new", methods=["POST"])
def maintenance_new():
    unit_id = request.form.get("unit_id", type=int)
    issue = (request.form.get("issue") or "").strip()
    if not unit_id or not issue:
        flash("Choose a unit and describe the issue.", "error")
        return redirect(url_for("circulation.maintenance"))
    try:
        new_id = db.execute("INSERT INTO maintenance (unit_id, issue) VALUES (%s, %s)", (unit_id, issue[:255]))
        db.commit()
        flash(f"Maintenance ticket #{new_id} opened. The unit is now unavailable for allocation.", "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
    return redirect(url_for("circulation.maintenance"))


@bp.route("/maintenance/<int:ticket_id>", methods=["POST"])
def maintenance_update(ticket_id):
    if request.form.get("action") == "delete":
        try:
            n = db.execute("DELETE FROM maintenance WHERE maintenance_id = %s AND status = 'OPEN' "
                           "AND NOT EXISTS (SELECT 1 FROM damage_reports dr WHERE dr.maintenance_id = maintenance.maintenance_id)",
                           (ticket_id,))
            db.commit()
            flash("Ticket deleted." if n else "Only manually opened tickets that are still OPEN can be deleted.",
                  "success" if n else "error")
        except pymysql.MySQLError as e:
            db.rollback()
            flash(db.friendly_error(e), "error")
        return redirect(request.referrer or url_for("circulation.maintenance"))
    status = request.form.get("status")
    try:
        cost = Decimal(request.form.get("repair_cost") or "0")
    except InvalidOperation:
        flash("Repair cost must be a number.", "error")
        return redirect(request.referrer or url_for("circulation.maintenance"))
    if status not in MAINT_STATUSES:
        flash("Invalid status.", "error")
        return redirect(request.referrer or url_for("circulation.maintenance"))
    try:
        db.execute("UPDATE maintenance SET status = %s, repair_cost = %s WHERE maintenance_id = %s",
                   (status, cost, ticket_id))
        db.commit()
        extra = {"RESOLVED": " Unit restored to GOOD condition (trigger).",
                 "WRITTEN_OFF": " Unit retired from the pool (trigger)."}.get(status, "")
        flash(f"Ticket #{ticket_id} updated.{extra}", "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
    return redirect(request.referrer or url_for("circulation.maintenance"))
