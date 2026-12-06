-- =====================================================================
--  ReLoop - File 03: Views
--  Views hide join/aggregation complexity and give the application (and the
--  viva examiner) one-line access to derived, always-up-to-date information.
-- =====================================================================

-- ---------------------------------------------------------------------
-- V1. v_unit_status: every physical unit with its LIVE status.
--     Status is derived (never stored) using correlated EXISTS sub-queries,
--     so it can never go out of sync with allocations / maintenance.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_unit_status AS
SELECT  u.unit_id,
        u.asset_tag,
        u.resource_id,
        r.resource_name,
        c.category_name,
        u.owner_dept_id,
        d.dept_code                                   AS owner_dept,
        u.condition_state,
        u.storage_location,
        u.acquired_on,
        CASE
            WHEN u.condition_state = 'RETIRED' THEN 'RETIRED'
            WHEN EXISTS (SELECT 1 FROM maintenance m
                          WHERE m.unit_id = u.unit_id AND m.status IN ('OPEN','IN_PROGRESS'))
                 THEN 'IN_MAINTENANCE'
            WHEN EXISTS (SELECT 1 FROM allocations a
                          WHERE a.unit_id = u.unit_id AND a.status = 'CHECKED_OUT')
                 THEN 'CHECKED_OUT'
            WHEN u.condition_state = 'DAMAGED' THEN 'DAMAGED'
            WHEN EXISTS (SELECT 1 FROM allocations a
                          WHERE a.unit_id = u.unit_id AND a.status = 'RESERVED')
                 THEN 'RESERVED'
            ELSE 'AVAILABLE'
        END                                           AS live_status,
        (SELECT COUNT(*) FROM allocations a
          WHERE a.unit_id = u.unit_id AND a.status = 'RETURNED')    AS times_used,
        (SELECT MAX(a.returned_on) FROM allocations a
          WHERE a.unit_id = u.unit_id AND a.status = 'RETURNED')    AS last_returned_on
FROM resource_units u
JOIN resources   r ON r.resource_id = u.resource_id
JOIN categories  c ON c.category_id = r.category_id
JOIN departments d ON d.dept_id     = u.owner_dept_id;

-- ---------------------------------------------------------------------
-- V2. v_resource_inventory: catalogue-level stock position (view on a view).
--     LEFT JOIN keeps resources that have no units yet.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_resource_inventory AS
SELECT  r.resource_id,
        r.resource_name,
        r.sku,
        c.category_id,
        c.category_name,
        r.unit_value,
        r.single_use_cost,
        r.waste_per_use_kg,
        COUNT(s.unit_id)                                             AS total_units,
        COALESCE(SUM(s.live_status = 'AVAILABLE'), 0)                AS available_units,
        COALESCE(SUM(s.live_status = 'RESERVED'), 0)                 AS reserved_units,
        COALESCE(SUM(s.live_status = 'CHECKED_OUT'), 0)              AS checked_out_units,
        COALESCE(SUM(s.live_status IN ('IN_MAINTENANCE','DAMAGED')), 0) AS maintenance_units,
        COALESCE(SUM(s.live_status = 'RETIRED'), 0)                  AS retired_units,
        COALESCE(SUM(s.times_used), 0)                               AS total_reuses,
        ROUND(COALESCE(SUM(s.times_used), 0) * r.waste_per_use_kg, 2) AS waste_avoided_kg,
        ROUND(COALESCE(SUM(s.times_used), 0) * r.single_use_cost, 2)  AS cost_avoided,
        ROUND(SUM(CASE WHEN s.live_status <> 'RETIRED' THEN r.unit_value ELSE 0 END), 2) AS pool_value
FROM resources r
JOIN categories c         ON c.category_id = r.category_id
LEFT JOIN v_unit_status s ON s.resource_id = r.resource_id
GROUP BY r.resource_id, r.resource_name, r.sku, c.category_id, c.category_name,
         r.unit_value, r.single_use_cost, r.waste_per_use_kg;

-- ---------------------------------------------------------------------
-- V3. v_event_overview: one row per event with host, venue, organiser and
--     how much of its resource demand has been met.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_event_overview AS
SELECT  e.event_id,
        e.title,
        e.event_type,
        e.status,
        e.start_date,
        e.end_date,
        DATEDIFF(e.end_date, e.start_date) + 1                      AS duration_days,
        e.expected_attendance,
        d.dept_id,
        d.dept_code,
        d.dept_name,
        v.venue_name,
        m.full_name                                                  AS organizer,
        COALESCE(q.requested_qty, 0)                                 AS requested_qty,
        COALESCE(al.allocated_qty, 0)                                AS allocated_qty,
        COALESCE(al.returned_qty, 0)                                 AS returned_qty,
        COALESCE(al.damaged_qty, 0)                                  AS damaged_qty,
        CASE WHEN COALESCE(q.requested_qty, 0) = 0 THEN NULL
             ELSE ROUND(100 * LEAST(COALESCE(al.allocated_qty, 0), q.requested_qty) / q.requested_qty, 1)
        END                                                          AS fulfilment_pct
FROM events e
JOIN departments d ON d.dept_id   = e.dept_id
JOIN venues      v ON v.venue_id  = e.venue_id
JOIN members     m ON m.member_id = e.organizer_id
LEFT JOIN (SELECT rq.event_id, SUM(ri.qty_requested) AS requested_qty
             FROM requests rq
             JOIN request_items ri ON ri.request_id = rq.request_id
            WHERE rq.status IN ('PENDING','APPROVED','FULFILLED')
            GROUP BY rq.event_id) q
       ON q.event_id = e.event_id
LEFT JOIN (SELECT rq.event_id,
                  SUM(a.status IN ('RESERVED','CHECKED_OUT','RETURNED')) AS allocated_qty,
                  SUM(a.status = 'RETURNED')                              AS returned_qty,
                  SUM(a.return_condition = 'DAMAGED')                     AS damaged_qty
             FROM requests rq
             JOIN allocations a ON a.request_id = rq.request_id
            GROUP BY rq.event_id) al
       ON al.event_id = e.event_id;

-- ---------------------------------------------------------------------
-- V4. v_request_fulfilment: requested vs allocated, per request line.
--     An allocation counts towards a line when its unit is of that line's
--     resource type (resource read through resource_units - not stored twice).
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_request_fulfilment AS
SELECT  ri.request_id,
        rq.event_id,
        rq.status                                                    AS request_status,
        ri.resource_id,
        r.resource_name,
        ri.qty_requested,
        COUNT(a.allocation_id)                                       AS qty_allocated,
        GREATEST(CAST(ri.qty_requested AS SIGNED) - COUNT(a.allocation_id), 0) AS shortfall
FROM request_items ri
JOIN requests  rq ON rq.request_id = ri.request_id
JOIN resources r  ON r.resource_id = ri.resource_id
LEFT JOIN (allocations a
           JOIN resource_units ua ON ua.unit_id = a.unit_id)
       ON a.request_id   = ri.request_id
      AND ua.resource_id = ri.resource_id
      AND a.status IN ('RESERVED','CHECKED_OUT','RETURNED')
GROUP BY ri.request_id, rq.event_id, rq.status, ri.resource_id, r.resource_name, ri.qty_requested;

-- ---------------------------------------------------------------------
-- V5. v_department_impact: sustainability + accountability per department.
--     "Reuse" = one unit returned after being used at one of the dept's events.
-- ---------------------------------------------------------------------
CREATE OR REPLACE VIEW v_department_impact AS
SELECT  d.dept_id,
        d.dept_code,
        d.dept_name,
        (SELECT COUNT(*) FROM events e WHERE e.dept_id = d.dept_id AND e.status <> 'CANCELLED') AS events_hosted,
        COUNT(a.allocation_id)                                        AS units_reused,
        ROUND(COALESCE(SUM(r.waste_per_use_kg), 0), 2)                AS waste_avoided_kg,
        ROUND(COALESCE(SUM(r.single_use_cost), 0), 2)                 AS cost_avoided,
        COALESCE(SUM(a.return_condition = 'DAMAGED'), 0)              AS damaged_returns,
        CASE WHEN COUNT(a.allocation_id) = 0 THEN 0
             ELSE ROUND(100 * SUM(a.return_condition = 'DAMAGED') / COUNT(a.allocation_id), 2)
        END                                                           AS damage_rate_pct
FROM departments d
LEFT JOIN events      e  ON e.dept_id     = d.dept_id
LEFT JOIN requests    rq ON rq.event_id   = e.event_id
LEFT JOIN allocations a  ON a.request_id  = rq.request_id AND a.status = 'RETURNED'
LEFT JOIN resource_units ua ON ua.unit_id  = a.unit_id
LEFT JOIN resources   r  ON r.resource_id = ua.resource_id
GROUP BY d.dept_id, d.dept_code, d.dept_name;
