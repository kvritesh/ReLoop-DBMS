"""Resource requests: create with line items, review, auto-allocate (stored
procedure), check-out and return. All state rules live in MySQL triggers; the
routes only issue the SQL and report what the database decided."""
from __future__ import annotations

import pymysql
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from .. import db

bp = Blueprint("requests", __name__)

STATUSES = ["PENDING", "APPROVED", "FULFILLED", "REJECTED", "CANCELLED"]


def _back(request_id):
    return redirect(url_for("requests.detail", item_id=request_id))


def _run(request_id, fn, success: str):
    """Run fn() in a transaction, commit, flash; roll back and show the DB's reason on failure."""
    try:
        result = fn()
        db.commit()
        flash(success.format(result=result), "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
    return _back(request_id)


@bp.route("/requests")
def index():
    status = request.args.get("status", "")
    args, where = [], ""
    if status in STATUSES:
        where, args = "WHERE rq.status = %s", [status]
    rows = db.query(f"""
        SELECT rq.request_id, rq.request_date, rq.priority, rq.status, e.event_id, e.title, e.start_date,
               d.dept_code, m.full_name AS requester,
               COUNT(f.resource_id) AS line_count, COALESCE(SUM(f.qty_requested),0) AS qty,
               COALESCE(SUM(f.qty_allocated),0) AS allocated
          FROM requests rq
          JOIN events e ON e.event_id = rq.event_id
          JOIN departments d ON d.dept_id = e.dept_id
          JOIN members m ON m.member_id = rq.requested_by
          LEFT JOIN v_request_fulfilment f ON f.request_id = rq.request_id
          {where}
         GROUP BY rq.request_id, rq.request_date, rq.priority, rq.status, e.event_id, e.title, e.start_date,
                  d.dept_code, m.full_name
         ORDER BY FIELD(rq.status,'PENDING','APPROVED','REJECTED','FULFILLED','CANCELLED'), e.start_date DESC""",
                    args)
    counts = {r["status"]: r["n"] for r in db.query("SELECT status, COUNT(*) AS n FROM requests GROUP BY status")}
    return render_template("requests/list.html", rows=rows, counts=counts, status=status, statuses=STATUSES)


@bp.route("/api/availability/<int:event_id>")
def availability(event_id):
    """JSON: free units per resource for an event's date window (stored function)."""
    ev = db.query("SELECT start_date, end_date FROM events WHERE event_id = %s", (event_id,), one=True)
    if not ev:
        abort(404)
    rows = db.query("""SELECT resource_id, fn_available_units(resource_id, %s, %s) AS free FROM resources""",
                    (ev["start_date"], ev["end_date"]))
    return jsonify({"start": ev["start_date"].isoformat(), "end": ev["end_date"].isoformat(),
                    "free": {str(r["resource_id"]): r["free"] for r in rows}})


@bp.route("/requests/new", methods=["GET", "POST"])
def create():
    events = db.query("""SELECT event_id, title, start_date, end_date, dept_id, organizer_id FROM events
                          WHERE status IN ('PLANNED','ONGOING') AND end_date >= CURRENT_DATE ORDER BY start_date""")
    members = db.query("""SELECT m.member_id, m.full_name, d.dept_code FROM members m
                           JOIN departments d ON d.dept_id = m.dept_id WHERE m.is_active ORDER BY m.full_name""")
    resources = db.query("""SELECT r.resource_id, r.resource_name, r.sku, c.category_name,
                                   (SELECT COUNT(*) FROM resource_units u WHERE u.resource_id = r.resource_id
                                       AND u.condition_state <> 'RETIRED') AS pool
                              FROM resources r JOIN categories c ON c.category_id = r.category_id
                             ORDER BY c.category_name, r.resource_name""")
    form = request.form if request.method == "POST" else request.args
    if request.method == "POST":
        event_id = form.get("event_id", type=int)
        requester = form.get("requested_by", type=int)
        priority = form.get("priority", "NORMAL")
        lines: dict[int, int] = {}
        errors = []
        for rid, qty in zip(form.getlist("resource_id"), form.getlist("qty")):
            if not rid and not qty:
                continue
            try:
                rid_i, qty_i = int(rid), int(qty)
            except ValueError:
                errors.append("Every line needs a resource and a whole-number quantity.")
                continue
            if qty_i < 1 or qty_i > 500:
                errors.append("Quantities must be between 1 and 500.")
                continue
            lines[rid_i] = lines.get(rid_i, 0) + qty_i  # merge duplicate resource rows
        if not event_id:
            errors.append("Choose an event.")
        if not requester:
            errors.append("Choose who is requesting.")
        if priority not in ("LOW", "NORMAL", "HIGH"):
            errors.append("Invalid priority.")
        if not lines:
            errors.append("Add at least one resource line.")
        if errors:
            flash(" ".join(dict.fromkeys(errors)), "error")
        else:
            try:
                new_id = db.execute("INSERT INTO requests (event_id, requested_by, priority) VALUES (%s, %s, %s)",
                                    (event_id, requester, priority))
                for rid_i, qty_i in lines.items():
                    db.execute("INSERT INTO request_items (request_id, resource_id, qty_requested) "
                               "VALUES (%s, %s, %s)", (new_id, rid_i, qty_i))
                db.execute("INSERT INTO activity_log (entity_type, entity_id, action, details) "
                           "VALUES ('request', %s, 'REQUEST_PENDING', CONCAT('Request #', %s, ' submitted'))",
                           (new_id, new_id))
                db.commit()
                flash(f"Request #{new_id} submitted with {len(lines)} line(s). It now awaits review.", "success")
                return _back(new_id)
            except pymysql.MySQLError as e:
                db.rollback()
                flash(db.friendly_error(e), "error")
    return render_template("requests/new.html", events=events, members=members, resources=resources, form=form)


@bp.route("/requests/<int:item_id>")
def detail(item_id):
    rq = db.query("""
        SELECT rq.*, e.title, e.start_date, e.end_date, e.status AS event_status, e.dept_id,
               d.dept_code, v.venue_name, m.full_name AS requester, rv.full_name AS reviewer
          FROM requests rq JOIN events e ON e.event_id = rq.event_id
          JOIN departments d ON d.dept_id = e.dept_id JOIN venues v ON v.venue_id = e.venue_id
          JOIN members m ON m.member_id = rq.requested_by
          LEFT JOIN members rv ON rv.member_id = rq.reviewed_by
         WHERE rq.request_id = %s""", (item_id,), one=True)
    if not rq:
        abort(404)
    items = db.query("""
        SELECT f.*, fn_available_units(f.resource_id, %s, %s) AS free_in_window, ri.purpose
          FROM v_request_fulfilment f
          JOIN request_items ri ON ri.request_id = f.request_id AND ri.resource_id = f.resource_id
         WHERE f.request_id = %s ORDER BY f.resource_name""", (rq["start_date"], rq["end_date"], item_id))
    allocations = db.query("""
        SELECT a.*, u.asset_tag, u.condition_state, r.resource_name, d.dept_code AS owner_dept
          FROM allocations a JOIN resource_units u ON u.unit_id = a.unit_id
          JOIN resources r ON r.resource_id = u.resource_id JOIN departments d ON d.dept_id = u.owner_dept_id
         WHERE a.request_id = %s
         ORDER BY FIELD(a.status,'CHECKED_OUT','RESERVED','RETURNED','CANCELLED'), r.resource_name, u.asset_tag""",
                           (item_id,))
    reviewers = db.query("""SELECT member_id, full_name, role FROM members
                             WHERE role IN ('COORDINATOR','ADMIN') AND is_active ORDER BY full_name""")
    resources = db.query("SELECT resource_id, resource_name FROM resources ORDER BY resource_name")
    status_counts = {}
    for a in allocations:
        status_counts[a["status"]] = status_counts.get(a["status"], 0) + 1
    return render_template("requests/detail.html", rq=rq, items=items, allocations=allocations,
                           reviewers=reviewers, resources=resources, status_counts=status_counts)


# ---- review -------------------------------------------------------------
@bp.route("/requests/<int:item_id>/review", methods=["POST"])
def review(item_id):
    decision = request.form.get("decision")
    reviewer = request.form.get("reviewed_by", type=int)
    note = (request.form.get("review_note") or "").strip()[:255] or None
    if decision not in ("APPROVED", "REJECTED") or not reviewer:
        flash("Choose a reviewer and a decision.", "error")
        return _back(item_id)
    return _run(item_id, lambda: db.execute(
        "UPDATE requests SET status = %s, reviewed_by = %s, review_note = %s WHERE request_id = %s",
        (decision, reviewer, note, item_id)), f"Request {decision.lower()}.")


@bp.route("/requests/<int:item_id>/resubmit", methods=["POST"])
def resubmit(item_id):
    return _run(item_id, lambda: db.execute("UPDATE requests SET status = 'PENDING' WHERE request_id = %s",
                                            (item_id,)), "Request moved back to PENDING for another review.")


@bp.route("/requests/<int:item_id>/cancel", methods=["POST"])
def cancel(item_id):
    return _run(item_id, lambda: db.execute("UPDATE requests SET status = 'CANCELLED' WHERE request_id = %s",
                                            (item_id,)),
                "Request cancelled; any reserved units were released (trigger trg_requests_after_update).")


@bp.route("/requests/<int:item_id>/delete", methods=["POST"])
def delete(item_id):
    status = db.scalar("SELECT status FROM requests WHERE request_id = %s", (item_id,))
    if status not in ("PENDING", "REJECTED", "CANCELLED"):
        flash("Only pending, rejected or cancelled requests can be deleted.", "error")
        return _back(item_id)
    used = db.scalar("SELECT COUNT(*) FROM allocations WHERE request_id = %s AND status IN "
                     "('CHECKED_OUT','RETURNED')", (item_id,))
    if used:
        flash("This request has circulation history and is kept for the record.", "error")
        return _back(item_id)
    try:
        db.execute("DELETE FROM requests WHERE request_id = %s", (item_id,))  # items cascade (ON DELETE CASCADE)
        db.commit()
        flash(f"Request #{item_id} and its lines were deleted (ON DELETE CASCADE).", "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
        return _back(item_id)
    return redirect(url_for("requests.index"))


# ---- request lines (only while PENDING) --------------------------------
def _require_pending(item_id) -> bool:
    if db.scalar("SELECT status FROM requests WHERE request_id = %s", (item_id,)) != "PENDING":
        flash("Lines can only be changed while the request is PENDING.", "error")
        return False
    return True


@bp.route("/requests/<int:item_id>/items", methods=["POST"])
def add_item(item_id):
    if not _require_pending(item_id):
        return _back(item_id)
    rid = request.form.get("resource_id", type=int)
    qty = request.form.get("qty", type=int)
    if not rid or not qty:
        flash("Choose a resource and quantity.", "error")
        return _back(item_id)
    return _run(item_id, lambda: db.execute(
        "INSERT INTO request_items (request_id, resource_id, qty_requested) VALUES (%s, %s, %s)",
        (item_id, rid, qty)), "Line added.")


@bp.route("/requests/<int:item_id>/items/<int:resource_id>", methods=["POST"])
def update_item(item_id, resource_id):
    if not _require_pending(item_id):
        return _back(item_id)
    if request.form.get("action") == "delete":
        return _run(item_id, lambda: db.execute(
            "DELETE FROM request_items WHERE request_id = %s AND resource_id = %s", (item_id, resource_id)),
            "Line removed.")
    qty = request.form.get("qty", type=int)
    if qty is None:
        flash("Quantity must be a whole number.", "error")
        return _back(item_id)
    return _run(item_id, lambda: db.execute(
        "UPDATE request_items SET qty_requested = %s WHERE request_id = %s AND resource_id = %s",
        (qty, item_id, resource_id)), "Quantity updated.")


# ---- allocation & circulation -------------------------------------------
@bp.route("/requests/<int:item_id>/allocate", methods=["POST"])
def allocate(item_id):
    def go():
        n = db.call_auto_allocate(item_id)
        short = db.scalar("SELECT COALESCE(SUM(shortfall),0) FROM v_request_fulfilment WHERE request_id = %s",
                          (item_id,))
        return n, int(short)
    try:
        n, short = go()
        db.commit()
        msg = f"sp_auto_allocate reserved {n} unit(s)."
        if short:
            flash(msg + f" {short} unit(s) are still short - the pool cannot cover the full request for these dates.",
                  "warning")
        else:
            flash(msg + " The request is fully covered.", "success")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
    return _back(item_id)


@bp.route("/requests/<int:item_id>/checkout-all", methods=["POST"])
def checkout_all(item_id):
    return _run(item_id, lambda: db.execute(
        "UPDATE allocations SET status = 'CHECKED_OUT' WHERE request_id = %s AND status = 'RESERVED'",
        (item_id,)), "{result} unit(s) checked out.")


@bp.route("/requests/<int:item_id>/return-all", methods=["POST"])
def return_all(item_id):
    return _run(item_id, lambda: db.execute(
        "UPDATE allocations SET status = 'RETURNED', return_condition = 'GOOD' "
        "WHERE request_id = %s AND status = 'CHECKED_OUT'", (item_id,)),
        "{result} unit(s) returned in GOOD condition.")


@bp.route("/allocations/<int:alloc_id>/<action>", methods=["POST"])
def allocation_action(alloc_id, action):
    a = db.query("SELECT request_id FROM allocations WHERE allocation_id = %s", (alloc_id,), one=True)
    if not a:
        abort(404)
    rid = a["request_id"]
    if action == "checkout":
        return _run(rid, lambda: db.execute("UPDATE allocations SET status = 'CHECKED_OUT' WHERE allocation_id = %s",
                                            (alloc_id,)), "Unit checked out.")
    if action == "cancel":
        return _run(rid, lambda: db.execute("UPDATE allocations SET status = 'CANCELLED' WHERE allocation_id = %s",
                                            (alloc_id,)), "Reservation cancelled; unit released to the pool.")
    if action == "return":
        cond = request.form.get("return_condition")
        notes = (request.form.get("return_notes") or "").strip()[:255] or None
        if cond not in ("NEW", "GOOD", "FAIR", "DAMAGED"):
            flash("Record the condition of the returned unit.", "error")
            return _back(rid)
        msg = "Unit returned."
        if cond == "DAMAGED":
            msg += " A maintenance ticket was opened automatically (trigger trg_allocations_after_update)."
        return _run(rid, lambda: db.execute(
            "UPDATE allocations SET status = 'RETURNED', return_condition = %s, return_notes = %s "
            "WHERE allocation_id = %s", (cond, notes, alloc_id)), msg)
    abort(404)
