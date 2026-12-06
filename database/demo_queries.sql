-- =====================================================================
--  ReLoop - Demonstration queries for the DBMS viva
--  Each block starts with "-- @q <Group> | <Title>". The SQL Lab page in the
--  app (/sql-lab) reads this file and runs the SELECT queries live.
--  Run by hand in MySQL Workbench after:  USE reloop;
-- =====================================================================

-- @q 1. Joins | Q1 INNER JOIN - events with host department, venue and organiser
-- Four tables joined on their foreign keys; only rows with a match in every table are returned.
SELECT e.event_id, e.title, d.dept_code, v.venue_name, m.full_name AS organiser,
       e.start_date, e.end_date, e.status
  FROM events e
  INNER JOIN departments d ON d.dept_id   = e.dept_id
  INNER JOIN venues      v ON v.venue_id  = e.venue_id
  INNER JOIN members     m ON m.member_id = e.organizer_id
 ORDER BY e.start_date;

-- @q 1. Joins | Q2 LEFT OUTER JOIN - every category with its resource types (even empty ones)
-- Categories with no resources still appear, with NULL / 0 on the right-hand side.
SELECT c.category_name, r.resource_name, r.sku,
       COUNT(u.unit_id) AS units
  FROM categories c
  LEFT JOIN resources      r ON r.category_id = c.category_id
  LEFT JOIN resource_units u ON u.resource_id = r.resource_id
 GROUP BY c.category_name, r.resource_name, r.sku
 ORDER BY c.category_name, r.resource_name;

-- @q 1. Joins | Q3 RIGHT OUTER JOIN - departments and their upcoming events (including none)
-- All departments are kept; departments with no upcoming event show NULL.
SELECT d.dept_code, d.dept_name, e.title AS upcoming_event, e.start_date
  FROM events e
 RIGHT JOIN departments d
         ON d.dept_id = e.dept_id
        AND e.start_date >= CURRENT_DATE
        AND e.status <> 'CANCELLED'
 ORDER BY d.dept_code, e.start_date;

-- @q 1. Joins | Q4 SELF JOIN - pairs of events whose dates overlap (resource contention)
-- The events table is joined to itself; e1.event_id < e2.event_id avoids duplicate pairs.
SELECT e1.title AS event_a, e1.start_date AS a_start, e1.end_date AS a_end,
       e2.title AS event_b, e2.start_date AS b_start, e2.end_date AS b_end
  FROM events e1
  JOIN events e2
    ON e1.event_id < e2.event_id
   AND e1.start_date <= e2.end_date
   AND e2.start_date <= e1.end_date
 WHERE e1.status <> 'CANCELLED' AND e2.status <> 'CANCELLED';

-- @q 1. Joins | Q5 Multi-table JOIN - full circulation trail of one physical unit
-- Seven tables: unit -> resource -> allocation -> request -> event -> department, plus the owner department.
SELECT u.asset_tag, r.resource_name, own.dept_code AS owner, e.title AS used_at,
       bor.dept_code AS borrower, a.status, a.checked_out_on, a.returned_on, a.return_condition
  FROM resource_units u
  JOIN resources   r   ON r.resource_id  = u.resource_id
  JOIN departments own ON own.dept_id    = u.owner_dept_id
  JOIN allocations a   ON a.unit_id      = u.unit_id
  JOIN requests    rq  ON rq.request_id  = a.request_id
  JOIN events      e   ON e.event_id     = rq.event_id
  JOIN departments bor ON bor.dept_id    = e.dept_id
 WHERE u.asset_tag = 'AV-MIC-001'
 ORDER BY e.start_date;

-- @q 2. Aggregates | Q6 COUNT, SUM, AVG, MIN, MAX - value of the pool by category
-- GROUP BY with all five aggregate functions; HAVING keeps categories worth more than Rs 50,000.
SELECT c.category_name,
       COUNT(u.unit_id)              AS units,
       SUM(r.unit_value)             AS total_value,
       ROUND(AVG(r.unit_value), 2)   AS avg_unit_value,
       MIN(r.unit_value)             AS cheapest_item,
       MAX(r.unit_value)             AS costliest_item
  FROM categories c
  JOIN resources      r ON r.category_id = c.category_id
  JOIN resource_units u ON u.resource_id = r.resource_id
 WHERE u.condition_state <> 'RETIRED'
 GROUP BY c.category_name
HAVING SUM(r.unit_value) > 50000
 ORDER BY total_value DESC;

-- @q 2. Aggregates | Q7 Monthly reuse trend (GROUP BY on an expression)
-- Every RETURNED allocation is one reuse; the resource type is reached through the unit (3NF: it is not stored on allocations).
SELECT DATE_FORMAT(a.returned_on, '%Y-%m')  AS month,
       COUNT(*)                             AS reuses,
       ROUND(SUM(r.waste_per_use_kg), 1)    AS waste_avoided_kg,
       SUM(r.single_use_cost)               AS cost_avoided
  FROM allocations a
  JOIN resource_units u ON u.unit_id     = a.unit_id
  JOIN resources      r ON r.resource_id = u.resource_id
 WHERE a.status = 'RETURNED'
 GROUP BY DATE_FORMAT(a.returned_on, '%Y-%m')
 ORDER BY month;

-- @q 2. Aggregates | Q8 Request statistics per department (COUNT DISTINCT, AVG of a derived total)
SELECT d.dept_code,
       COUNT(DISTINCT rq.request_id)                      AS requests,
       SUM(ri.qty_requested)                              AS units_requested,
       ROUND(SUM(ri.qty_requested) / COUNT(DISTINCT rq.request_id), 1) AS avg_units_per_request,
       MAX(ri.qty_requested)                              AS largest_single_line
  FROM departments d
  JOIN events        e  ON e.dept_id     = d.dept_id
  JOIN requests      rq ON rq.event_id   = e.event_id
  JOIN request_items ri ON ri.request_id = rq.request_id
 GROUP BY d.dept_code
 ORDER BY units_requested DESC;

-- @q 3. Nested queries | Q9 Scalar subquery - resource types more valuable than the average
SELECT resource_name, sku, unit_value
  FROM resources
 WHERE unit_value > (SELECT AVG(unit_value) FROM resources)
 ORDER BY unit_value DESC;

-- @q 3. Nested queries | Q10 IN subquery - organisers whose events returned damaged items
SELECT m.full_name, m.email, d.dept_code
  FROM members m
  JOIN departments d ON d.dept_id = m.dept_id
 WHERE m.member_id IN (SELECT e.organizer_id
                         FROM events e
                         JOIN requests    rq ON rq.event_id  = e.event_id
                         JOIN allocations a  ON a.request_id = rq.request_id
                        WHERE a.return_condition = 'DAMAGED');

-- @q 3. Nested queries | Q11 NOT EXISTS - resource types that have never been requested
SELECT r.resource_name, r.sku
  FROM resources r
 WHERE NOT EXISTS (SELECT 1 FROM request_items ri WHERE ri.resource_id = r.resource_id);

-- @q 3. Nested queries | Q12 Correlated subquery - most-requested resource for each event
-- The inner query is re-evaluated for every event row (it refers to e.event_id).
SELECT e.title,
       (SELECT r.resource_name
          FROM requests rq
          JOIN request_items ri ON ri.request_id = rq.request_id
          JOIN resources r      ON r.resource_id = ri.resource_id
         WHERE rq.event_id = e.event_id
         ORDER BY ri.qty_requested DESC
         LIMIT 1) AS most_requested_resource
  FROM events e
 WHERE e.status <> 'CANCELLED'
 ORDER BY e.start_date;

-- @q 3. Nested queries | Q13 Derived table - departments that reuse more than the campus average
SELECT t.dept_code, t.units_reused
  FROM (SELECT d.dept_code, COUNT(a.allocation_id) AS units_reused
          FROM departments d
          LEFT JOIN events      e  ON e.dept_id    = d.dept_id
          LEFT JOIN requests    rq ON rq.event_id  = e.event_id
          LEFT JOIN allocations a  ON a.request_id = rq.request_id AND a.status = 'RETURNED'
         GROUP BY d.dept_code) AS t
 WHERE t.units_reused > (SELECT AVG(x.n)
                           FROM (SELECT COUNT(a2.allocation_id) AS n
                                   FROM departments d2
                                   LEFT JOIN events      e2  ON e2.dept_id    = d2.dept_id
                                   LEFT JOIN requests    rq2 ON rq2.event_id  = e2.event_id
                                   LEFT JOIN allocations a2  ON a2.request_id = rq2.request_id
                                                            AND a2.status = 'RETURNED'
                                  GROUP BY d2.dept_id) AS x)
 ORDER BY t.units_reused DESC;

-- @q 3. Nested queries | Q14 ANY / ALL - units used more often than every Folding Chair
SELECT s.asset_tag, s.resource_name, s.times_used
  FROM v_unit_status s
 WHERE s.times_used > ALL (SELECT s2.times_used FROM v_unit_status s2
                            WHERE s2.resource_name = 'Folding Chair')
 ORDER BY s.times_used DESC;

-- @q 4. Views | Q15 v_unit_status - what is out right now?
SELECT asset_tag, resource_name, owner_dept, condition_state, live_status, times_used
  FROM v_unit_status
 WHERE live_status IN ('CHECKED_OUT','IN_MAINTENANCE','RESERVED')
 ORDER BY live_status, asset_tag;

-- @q 4. Views | Q16 v_resource_inventory - stock position and impact per resource type
SELECT resource_name, total_units, available_units, reserved_units, checked_out_units,
       maintenance_units, total_reuses, waste_avoided_kg, cost_avoided
  FROM v_resource_inventory
 ORDER BY cost_avoided DESC;

-- @q 4. Views | Q17 v_event_overview - upcoming events and how much demand is covered
SELECT title, dept_code, start_date, status, requested_qty, allocated_qty, fulfilment_pct
  FROM v_event_overview
 WHERE end_date >= CURRENT_DATE
 ORDER BY start_date;

-- @q 4. Views | Q18 v_department_impact - sustainability and damage scorecard
SELECT * FROM v_department_impact ORDER BY cost_avoided DESC;

-- @q 4. Views | Q19 v_request_fulfilment - open request lines with a shortfall
SELECT request_id, resource_name, qty_requested, qty_allocated, shortfall
  FROM v_request_fulfilment
 WHERE request_status IN ('PENDING','APPROVED') AND shortfall > 0
 ORDER BY request_id, shortfall DESC;

-- @q 5. Advanced | Q20 Stored function - free units for every Utsav request line
SELECT r.resource_name, ri.qty_requested,
       fn_available_units(ri.resource_id, e.start_date, e.end_date) AS free_in_window
  FROM request_items ri
  JOIN requests  rq ON rq.request_id = ri.request_id
  JOIN events    e  ON e.event_id    = rq.event_id
  JOIN resources r  ON r.resource_id = ri.resource_id
 WHERE e.title LIKE 'Utsav%';

-- @q 5. Advanced | Q21 Window function - rank departments by cost avoided
SELECT dept_code, cost_avoided,
       RANK()       OVER (ORDER BY cost_avoided DESC) AS savings_rank,
       ROUND(100 * cost_avoided / SUM(cost_avoided) OVER (), 1) AS share_pct
  FROM v_department_impact;

-- @q 5. Advanced | Q22 UNION ALL - one timeline of circulation and maintenance events
SELECT a.checked_out_on AS happened_at, 'CHECK-OUT' AS kind, u.asset_tag
  FROM allocations a JOIN resource_units u ON u.unit_id = a.unit_id
 WHERE a.checked_out_on IS NOT NULL
UNION ALL
SELECT TIMESTAMP(m.reported_on), 'MAINTENANCE', u.asset_tag
  FROM maintenance m JOIN resource_units u ON u.unit_id = m.unit_id
 ORDER BY happened_at DESC
 LIMIT 20;

-- @q 5. Advanced | Q23 Triggers installed in the database (data dictionary)
SELECT trigger_name, action_timing, event_manipulation, event_object_table
  FROM information_schema.triggers
 WHERE trigger_schema = DATABASE()
 ORDER BY event_object_table, action_timing;

-- @q 6. DML (run in Workbench) | D1 INSERT - create an event
-- Every column value is validated by NOT NULL / CHECK / FOREIGN KEY constraints.
INSERT INTO events (title, event_type, dept_id, organizer_id, venue_id, start_date, end_date, expected_attendance)
VALUES ('Code Kata Night', 'WORKSHOP', 1, 2, 6, '2027-02-05', '2027-02-05', 50);

-- @q 6. DML (run in Workbench) | D2 UPDATE - approve a pending request (trigger stamps reviewed_on)
UPDATE requests SET status = 'APPROVED', reviewed_by = 19, review_note = 'Approved for Utsav'
 WHERE request_id = 19 AND status = 'PENDING';

-- @q 6. DML (run in Workbench) | D3 CALL - smart allocation via stored procedure
CALL sp_auto_allocate(19, @allocated);

-- @q 6. DML (run in Workbench) | D4 UPDATE - return a unit damaged (trigger opens maintenance)
UPDATE allocations SET status = 'RETURNED', return_condition = 'DAMAGED', return_notes = 'Cracked casing'
 WHERE allocation_id = 1 AND status = 'CHECKED_OUT';

-- @q 6. DML (run in Workbench) | D5 DELETE - remove a request line (only while PENDING in the app)
DELETE FROM request_items WHERE request_id = 21 AND resource_id = 1;

-- @q 6. DML (run in Workbench) | D6 Constraint demo - CHECK rejects an event that ends before it starts
-- Expected: ERROR 3819 Check constraint 'ck_event_dates' is violated.
INSERT INTO events (title, event_type, dept_id, organizer_id, venue_id, start_date, end_date)
VALUES ('Broken Dates', 'SEMINAR', 1, 2, 2, '2027-03-10', '2027-03-01');
