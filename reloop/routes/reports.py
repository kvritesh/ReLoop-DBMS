"""Analytical reports. Each report is one SQL statement shown alongside its result."""
from __future__ import annotations

import datetime as dt

from flask import Blueprint, abort, render_template, request

from .. import db

bp = Blueprint("reports", __name__, url_prefix="/reports")

REPORTS = [
    {
        "slug": "utilization",
        "title": "Resource utilisation",
        "question": "How intensively is each resource type used over a period? Low utilisation means the pool "
                    "could be shared more widely before anyone buys more.",
        "concepts": "LEFT JOIN to a derived table, SUM, DATEDIFF with LEAST/GREATEST clipping, scalar subquery",
        "params": {"date_from": "2026-07-01", "date_to": "2026-12-31"},
        "bar": ("resource_name", "utilization_pct", "%"),
        "sql": """
SELECT r.resource_name,
       c.category_name,
       (SELECT COUNT(*) FROM resource_units u
         WHERE u.resource_id = r.resource_id AND u.condition_state <> 'RETIRED')     AS units,
       COALESCE(b.bookings, 0)                                                         AS bookings,
       COALESCE(b.unit_days, 0)                                                        AS unit_days_used,
       ROUND(100 * COALESCE(b.unit_days, 0) /
             NULLIF((SELECT COUNT(*) FROM resource_units u
                      WHERE u.resource_id = r.resource_id AND u.condition_state <> 'RETIRED')
                    * (DATEDIFF(%(date_to)s, %(date_from)s) + 1), 0), 1)               AS utilization_pct
  FROM resources r
  JOIN categories c ON c.category_id = r.category_id
  LEFT JOIN (SELECT ua.resource_id,
                    COUNT(*) AS bookings,
                    SUM(DATEDIFF(LEAST(e.end_date, %(date_to)s),
                                 GREATEST(e.start_date, %(date_from)s)) + 1) AS unit_days
               FROM allocations a
               JOIN resource_units ua ON ua.unit_id   = a.unit_id
               JOIN requests rq ON rq.request_id = a.request_id
               JOIN events   e  ON e.event_id    = rq.event_id
              WHERE a.status IN ('RESERVED','CHECKED_OUT','RETURNED')
                AND e.start_date <= %(date_to)s AND e.end_date >= %(date_from)s
              GROUP BY ua.resource_id) b ON b.resource_id = r.resource_id
 ORDER BY utilization_pct DESC""",
    },
    {
        "slug": "impact",
        "title": "Sustainability impact by category",
        "question": "How much disposable waste and money has circulation saved, per category, with a grand total?",
        "concepts": "View v_resource_inventory, GROUP BY ... WITH ROLLUP, GROUPING(), SUM, AVG",
        "bar": ("category", "cost_avoided", "₹"),
        "sql": """
SELECT IF(GROUPING(category_name), 'ALL CATEGORIES', category_name) AS category,
       COUNT(*)                                   AS resource_types,
       SUM(total_units)                           AS units,
       SUM(total_reuses)                          AS reuses,
       ROUND(SUM(waste_avoided_kg), 1)            AS waste_avoided_kg,
       ROUND(SUM(cost_avoided), 0)                AS cost_avoided,
       ROUND(SUM(cost_avoided) / NULLIF(SUM(total_reuses), 0), 2) AS avg_saving_per_reuse
  FROM v_resource_inventory
 GROUP BY category_name WITH ROLLUP
 ORDER BY GROUPING(category_name), cost_avoided DESC""",
    },
    {
        "slug": "departments",
        "title": "Department scorecard",
        "question": "Which departments benefit most from the shared pool, and who returns items damaged most often?",
        "concepts": "View v_department_impact, window function RANK() OVER, ORDER BY",
        "bar": ("dept_name", "cost_avoided", "₹"),
        "sql": """
SELECT RANK() OVER (ORDER BY cost_avoided DESC)  AS rank_by_savings,
       dept_code,
       dept_name,
       events_hosted,
       units_reused,
       waste_avoided_kg,
       cost_avoided,
       damaged_returns,
       damage_rate_pct
  FROM v_department_impact
 ORDER BY rank_by_savings, dept_code""",
    },
    {
        "slug": "sharing",
        "title": "Cross-department circulation",
        "question": "Whose equipment is used at whose events? This is the core value of a shared pool.",
        "concepts": "Same table joined twice (owner vs borrower department), 7-table INNER JOIN, COUNT, SUM",
        "bar": ("flow", "loans", ""),
        "sql": """
SELECT CONCAT(o.dept_code, ' → ', b.dept_code) AS flow,
       o.dept_name                            AS owner_department,
       b.dept_name                            AS borrowing_department,
       COUNT(*)                               AS loans,
       COUNT(DISTINCT e.event_id)             AS events,
       SUM(r.single_use_cost)                 AS spend_avoided
  FROM allocations a
  JOIN resource_units u  ON u.unit_id     = a.unit_id
  JOIN departments    o  ON o.dept_id     = u.owner_dept_id
  JOIN requests       rq ON rq.request_id = a.request_id
  JOIN events         e  ON e.event_id    = rq.event_id
  JOIN departments    b  ON b.dept_id     = e.dept_id
  JOIN resources      r  ON r.resource_id = u.resource_id
 WHERE a.status = 'RETURNED'
   AND o.dept_id <> b.dept_id
 GROUP BY o.dept_code, b.dept_code, o.dept_name, b.dept_name
 ORDER BY loans DESC
 LIMIT 25""",
    },
    {
        "slug": "idle",
        "title": "Idle assets",
        "question": "Which units have not been used recently? They are candidates for redistribution, lending to "
                    "other campuses or disposal, and they tie up capital.",
        "concepts": "Correlated NOT EXISTS subquery over a view, INTERVAL arithmetic",
        "params": {"days": "60"},
        "sql": """
SELECT s.asset_tag,
       s.resource_name,
       s.category_name,
       s.owner_dept,
       s.condition_state,
       s.times_used,
       DATE(s.last_returned_on)  AS last_used,
       r.unit_value
  FROM v_unit_status s
  JOIN resources r ON r.resource_id = s.resource_id
 WHERE s.live_status = 'AVAILABLE'
   AND NOT EXISTS (SELECT 1
                     FROM allocations a
                     JOIN requests rq ON rq.request_id = a.request_id
                     JOIN events   e  ON e.event_id    = rq.event_id
                    WHERE a.unit_id = s.unit_id
                      AND a.status <> 'CANCELLED'
                      AND e.end_date >= CURRENT_DATE - INTERVAL %(days)s DAY)
 ORDER BY r.unit_value DESC, s.asset_tag""",
    },
    {
        "slug": "shortages",
        "title": "Shortage forecast",
        "question": "For upcoming events, which requested resources cannot be covered by what is still free in "
                    "their date window? Plan early: borrow, reschedule or buy.",
        "concepts": "View v_request_fulfilment, stored function fn_available_units(), GREATEST, HAVING",
        "bar": ("resource_name", "projected_shortfall", ""),
        "sql": """
SELECT e.title                                                       AS event,
       e.start_date,
       f.request_id,
       f.request_status,
       f.resource_name,
       f.qty_requested,
       f.qty_allocated,
       fn_available_units(f.resource_id, e.start_date, e.end_date)  AS free_in_window,
       GREATEST(CAST(f.qty_requested AS SIGNED) - f.qty_allocated
                - fn_available_units(f.resource_id, e.start_date, e.end_date), 0) AS projected_shortfall
  FROM v_request_fulfilment f
  JOIN events e ON e.event_id = f.event_id
 WHERE f.request_status IN ('PENDING','APPROVED')
   AND e.end_date >= CURRENT_DATE
 HAVING projected_shortfall > 0
 ORDER BY e.start_date, projected_shortfall DESC""",
    },
    {
        "slug": "maintenance",
        "title": "Damage and repair hotspots",
        "question": "Which resource types break most often, what do repairs cost, and how long do they take?",
        "concepts": "INNER + LEFT JOIN, COUNT, SUM, AVG, MIN, MAX, conditional aggregation, HAVING",
        "bar": ("resource_name", "total_repair_cost", "₹"),
        "sql": """
SELECT r.resource_name,
       COUNT(*)                                                    AS tickets,
       COUNT(dr.allocation_id)                                     AS from_damaged_returns,
       SUM(m.status IN ('OPEN','IN_PROGRESS'))                     AS still_open,
       SUM(m.status = 'WRITTEN_OFF')                               AS written_off,
       SUM(m.repair_cost)                                          AS total_repair_cost,
       MIN(NULLIF(m.repair_cost, 0))                               AS cheapest_repair,
       MAX(m.repair_cost)                                          AS costliest_repair,
       ROUND(AVG(CASE WHEN m.status = 'RESOLVED'
                      THEN DATEDIFF(m.resolved_on, m.reported_on) END), 1) AS avg_days_to_fix
  FROM maintenance m
  JOIN resource_units u ON u.unit_id     = m.unit_id
  JOIN resources      r ON r.resource_id = u.resource_id
  LEFT JOIN damage_reports dr ON dr.maintenance_id = m.maintenance_id
 GROUP BY r.resource_id, r.resource_name
HAVING tickets >= 1
 ORDER BY total_repair_cost DESC, tickets DESC""",
    },
    {
        "slug": "payback",
        "title": "Payback on shared assets",
        "question": "Has buying reusable items paid off compared to renting / buying disposables every time?",
        "concepts": "Arithmetic on aggregates from a view, NULLIF to avoid division by zero, CASE",
        "bar": ("resource_name", "payback_pct", "%"),
        "sql": """
SELECT resource_name,
       total_units,
       total_reuses,
       ROUND(total_reuses / NULLIF(total_units, 0), 1)                   AS uses_per_unit,
       ROUND(unit_value * total_units, 0)                                AS invested,
       cost_avoided,
       ROUND(100 * cost_avoided / NULLIF(unit_value * total_units, 0), 1) AS payback_pct,
       CASE WHEN cost_avoided >= unit_value * total_units THEN 'Paid back'
            WHEN cost_avoided >= 0.5 * unit_value * total_units THEN 'Halfway'
            ELSE 'Early' END                                             AS verdict
  FROM v_resource_inventory
 WHERE total_units > 0
 ORDER BY payback_pct DESC""",
    },
]
BY_SLUG = {r["slug"]: r for r in REPORTS}


@bp.route("/")
def index():
    return render_template("reports/index.html", reports=REPORTS)


@bp.route("/<slug>")
def show(slug):
    rep = BY_SLUG.get(slug)
    if not rep:
        abort(404)
    params = {}
    for key, default in rep.get("params", {}).items():
        val = request.args.get(key, default)
        if key.startswith("date_"):
            try:
                val = dt.date.fromisoformat(val).isoformat()
            except ValueError:
                val = default
        elif key == "days":
            val = str(max(1, min(int(val) if val.isdigit() else int(default), 3650)))
        params[key] = val
    sql = rep["sql"].strip()
    with db.get_db().cursor() as cur:
        cur.execute(sql, params or None)
        columns = [d[0] for d in cur.description]
        rows = cur.fetchall()
    bar = None
    if rep.get("bar") and rows:
        label_col, value_col, unit = rep["bar"]
        values = [float(r[value_col] or 0) for r in rows if not str(r[label_col]).startswith("ALL ")]
        bar = {"label": label_col, "value": value_col, "unit": unit, "max": max(values or [1]) or 1}
    return render_template("reports/show.html", rep=rep, columns=columns, rows=rows, params=params, sql=sql,
                           bar=bar, reports=REPORTS)
