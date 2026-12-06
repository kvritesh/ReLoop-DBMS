"""Command-centre dashboard and live schema explorer."""
from __future__ import annotations

from flask import Blueprint, current_app, render_template

from .. import db

bp = Blueprint("dashboard", __name__)

KPI_SQL = """
SELECT
  (SELECT COUNT(*) FROM v_unit_status WHERE live_status <> 'RETIRED')                    AS units_in_pool,
  (SELECT COALESCE(SUM(pool_value), 0) FROM v_resource_inventory)                         AS pool_value,
  (SELECT COUNT(*) FROM v_unit_status WHERE live_status = 'AVAILABLE')                    AS available_now,
  (SELECT COUNT(*) FROM allocations WHERE status = 'CHECKED_OUT')                         AS out_now,
  (SELECT COUNT(*) FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
     JOIN events e ON e.event_id = rq.event_id
    WHERE a.status = 'CHECKED_OUT' AND e.end_date < CURRENT_DATE)                         AS overdue,
  (SELECT COUNT(*) FROM allocations WHERE status = 'RETURNED')                            AS total_reuses,
  (SELECT COALESCE(SUM(waste_avoided_kg), 0) FROM v_resource_inventory)                   AS waste_avoided,
  (SELECT COALESCE(SUM(cost_avoided), 0) FROM v_resource_inventory)                       AS cost_avoided,
  (SELECT COUNT(*) FROM maintenance WHERE status IN ('OPEN','IN_PROGRESS'))               AS open_maintenance,
  (SELECT COUNT(*) FROM requests WHERE status = 'PENDING')                                AS pending_requests,
  (SELECT COUNT(*) FROM events WHERE status IN ('PLANNED','ONGOING')
      AND start_date BETWEEN CURRENT_DATE AND CURRENT_DATE + INTERVAL 30 DAY)             AS upcoming_30
"""

TREND_SQL = """
SELECT DATE_FORMAT(a.returned_on, '%Y-%m')          AS month_key,
       DATE_FORMAT(a.returned_on, '%b %Y')          AS month_label,
       COUNT(*)                                     AS reuses,
       ROUND(SUM(r.waste_per_use_kg), 1)            AS waste_kg,
       ROUND(SUM(r.single_use_cost), 0)             AS cost_avoided
  FROM allocations a
  JOIN resource_units u ON u.unit_id = a.unit_id
  JOIN resources r ON r.resource_id = u.resource_id
 WHERE a.status = 'RETURNED'
 GROUP BY month_key, month_label
 ORDER BY month_key
"""


@bp.route("/")
def index():
    kpi = db.query(KPI_SQL, one=True)
    trend = db.query(TREND_SQL)
    status_mix = db.query("""SELECT live_status, COUNT(*) AS n FROM v_unit_status
                              GROUP BY live_status ORDER BY FIELD(live_status,'AVAILABLE','RESERVED',
                              'CHECKED_OUT','IN_MAINTENANCE','DAMAGED','RETIRED')""")
    upcoming = db.query("""SELECT * FROM v_event_overview
                            WHERE end_date >= CURRENT_DATE AND status IN ('PLANNED','ONGOING')
                            ORDER BY start_date LIMIT 7""")
    shortages = db.query("""
        SELECT e.event_id, e.title, e.start_date, f.request_id, f.resource_name, f.qty_requested, f.qty_allocated,
               fn_available_units(f.resource_id, e.start_date, e.end_date) AS free_in_window
          FROM v_request_fulfilment f JOIN events e ON e.event_id = f.event_id
         WHERE f.request_status IN ('PENDING','APPROVED') AND e.end_date >= CURRENT_DATE
           AND f.shortfall > fn_available_units(f.resource_id, e.start_date, e.end_date)
         ORDER BY e.start_date, f.resource_name LIMIT 8""")
    overdue = db.query("""
        SELECT rq.request_id, e.title, e.end_date, m.full_name AS organizer, m.phone,
               COUNT(*) AS units, DATEDIFF(CURRENT_DATE, e.end_date) AS days_late
          FROM allocations a JOIN requests rq ON rq.request_id = a.request_id
          JOIN events e ON e.event_id = rq.event_id JOIN members m ON m.member_id = e.organizer_id
         WHERE a.status = 'CHECKED_OUT' AND e.end_date < CURRENT_DATE
         GROUP BY rq.request_id, e.title, e.end_date, m.full_name, m.phone
         ORDER BY days_late DESC""")
    activity = db.query("SELECT * FROM activity_log ORDER BY logged_at DESC, log_id DESC LIMIT 9")
    top_impact = db.query("""SELECT category_name, SUM(total_reuses) AS reuses,
                                    SUM(waste_avoided_kg) AS waste, SUM(cost_avoided) AS cost
                               FROM v_resource_inventory GROUP BY category_name
                              ORDER BY cost DESC""")
    max_trend = max([t["reuses"] for t in trend] or [1])
    max_cost = max([float(t["cost"] or 0) for t in top_impact] or [1]) or 1
    return render_template("dashboard.html", kpi=kpi, trend=trend, max_trend=max_trend, status_mix=status_mix,
                           upcoming=upcoming, shortages=shortages, overdue=overdue, activity=activity,
                           top_impact=top_impact, max_cost=max_cost)


@bp.route("/schema")
def schema():
    name = current_app.config["DB_NAME"]
    tables = db.query("""SELECT table_name AS name, table_comment AS comment FROM information_schema.tables
                          WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY create_time, table_name""",
                      (name,))
    columns = db.query("""SELECT table_name AS tbl, column_name AS col, column_type AS type, is_nullable AS nullable,
                                 column_key AS colkey, column_default AS dflt, extra
                            FROM information_schema.columns WHERE table_schema = %s
                           ORDER BY table_name, ordinal_position""", (name,))
    fks = db.query("""SELECT k.table_name AS tbl, k.constraint_name AS name,
                             GROUP_CONCAT(k.column_name ORDER BY k.ordinal_position) AS cols,
                             k.referenced_table_name AS ref_table,
                             GROUP_CONCAT(k.referenced_column_name ORDER BY k.ordinal_position) AS ref_cols,
                             rc.update_rule, rc.delete_rule
                        FROM information_schema.key_column_usage k
                        JOIN information_schema.referential_constraints rc
                          ON rc.constraint_schema = k.constraint_schema AND rc.constraint_name = k.constraint_name
                       WHERE k.table_schema = %s AND k.referenced_table_name IS NOT NULL
                       GROUP BY k.table_name, k.constraint_name, k.referenced_table_name, rc.update_rule, rc.delete_rule
                       ORDER BY k.table_name""", (name,))
    checks = db.query("""SELECT tc.table_name AS tbl, cc.constraint_name AS name, cc.check_clause AS clause
                           FROM information_schema.check_constraints cc
                           JOIN information_schema.table_constraints tc
                             ON tc.constraint_schema = cc.constraint_schema AND tc.constraint_name = cc.constraint_name
                          WHERE cc.constraint_schema = %s ORDER BY tc.table_name""", (name,))
    uniques = db.query("""SELECT table_name AS tbl, constraint_name AS name FROM information_schema.table_constraints
                           WHERE table_schema = %s AND constraint_type = 'UNIQUE' ORDER BY table_name""", (name,))
    views = db.query("""SELECT table_name AS name FROM information_schema.views WHERE table_schema = %s
                         ORDER BY table_name""", (name,))
    triggers = db.query("""SELECT trigger_name AS name, action_timing AS timing, event_manipulation AS event,
                                  event_object_table AS tbl FROM information_schema.triggers
                            WHERE trigger_schema = %s ORDER BY event_object_table, action_timing""", (name,))
    routines = db.query("""SELECT routine_name AS name, routine_type AS type FROM information_schema.routines
                            WHERE routine_schema = %s ORDER BY routine_type, routine_name""", (name,))
    counts = {t["name"]: db.scalar(f"SELECT COUNT(*) FROM `{t['name']}`") for t in tables}
    by_table: dict = {}
    for c in columns:
        by_table.setdefault(c["tbl"], []).append(c)
    return render_template("schema.html", tables=tables, by_table=by_table, fks=fks, checks=checks, uniques=uniques,
                           views=views, triggers=triggers, routines=routines, counts=counts)
