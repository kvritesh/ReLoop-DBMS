"""Database-level tests: schema objects, constraints, views, function, procedure
and triggers - executed directly with SQL against MySQL. Every test rolls back."""
import pymysql
import pytest

pytestmark = pytest.mark.usefixtures("app")  # module-level fresh database


def one(conn, sql, args=None):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchone()


def run(conn, sql, args=None):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        return cur.rowcount


def new_approved_request(conn, event_id, lines):
    """Helper: create a request, add lines while PENDING, then approve it (as the app does)."""
    run(conn, "INSERT INTO requests (event_id, requested_by) VALUES (%s, 18)", (event_id,))
    rid = one(conn, "SELECT LAST_INSERT_ID() AS id")["id"]
    for resource_id, qty in lines:
        run(conn, "INSERT INTO request_items (request_id, resource_id, qty_requested) VALUES (%s, %s, %s)",
            (rid, resource_id, qty))
    run(conn, "UPDATE requests SET status = 'APPROVED', reviewed_by = 15 WHERE request_id = %s", (rid,))
    return rid


def test_schema_objects_exist(conn):
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.tables WHERE table_schema = DATABASE() "
                     "AND table_type = 'BASE TABLE'")["n"] == 13
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.views WHERE table_schema = DATABASE()")["n"] == 5
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.triggers WHERE trigger_schema = DATABASE()")["n"] == 16
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.routines WHERE routine_schema = DATABASE()")["n"] == 2
    fks = one(conn, "SELECT COUNT(*) n FROM information_schema.referential_constraints "
                    "WHERE constraint_schema = DATABASE()")["n"]
    assert fks == 17


def test_redundant_columns_are_gone(conn):
    """3NF regression guard: the two derivable attributes found in the audit must not come back."""
    with conn.cursor() as cur:
        cur.execute("SELECT table_name AS t, column_name AS c FROM information_schema.columns "
                    "WHERE table_schema = DATABASE()")
        cols = {(r["t"].lower(), r["c"].lower()) for r in cur.fetchall()}
    assert ("allocations", "resource_id") not in cols
    assert ("maintenance", "allocation_id") not in cols
    assert ("damage_reports", "allocation_id") in cols and ("damage_reports", "maintenance_id") in cols


def test_damage_reports_keys(conn):
    # both columns are candidate keys (PK + UNIQUE) - the optional 1:1 relationship
    with conn.cursor() as cur:
        cur.execute("SELECT constraint_type AS t, constraint_name AS n FROM information_schema.table_constraints "
                    "WHERE table_schema = DATABASE() AND table_name = 'damage_reports'")
        rows = {(r["t"], r["n"]) for r in cur.fetchall()}
    assert ("PRIMARY KEY", "PRIMARY") in rows and ("UNIQUE", "uq_damage_maintenance") in rows


def test_seed_counts(test_db):
    assert test_db["departments"] == 8
    assert test_db["events"] == 22
    assert test_db["resource_units"] == 260
    assert test_db["allocations"] > 1000
    assert test_db["maintenance"] >= 20
    assert test_db["damage_reports"] == 22


@pytest.mark.parametrize("sql, code", [
    ("INSERT INTO events (title, event_type, dept_id, organizer_id, venue_id, start_date, end_date) "
     "VALUES ('Bad dates', 'SEMINAR', 1, 2, 2, '2027-03-10', '2027-03-01')", 3819),            # CHECK
    ("INSERT INTO departments (dept_code, dept_name) VALUES ('cse', 'lowercase code')", 3819),  # CHECK regex
    ("INSERT INTO departments (dept_code, dept_name) VALUES ('CSE', 'Duplicate code')", 1062),  # UNIQUE
    ("INSERT INTO members (dept_id, full_name, email) VALUES (999, 'Ghost', 'g@x.edu')", 1452),  # FK
    ("INSERT INTO members (dept_id, full_name, email) VALUES (1, 'Bad mail', 'not-an-email')", 3819),
    ("INSERT INTO request_items (request_id, resource_id, qty_requested) VALUES (21, 2, 0)", 3819),
    ("INSERT INTO resources (category_id, resource_name, sku, unit_value) VALUES (1, 'Neg', 'NEG-1', -5)", 3819),
    ("DELETE FROM departments WHERE dept_id = 1", 1451),                                         # FK RESTRICT
    ("INSERT INTO venues (venue_name, building, capacity) VALUES (NULL, 'X', 10)", 1048),        # NOT NULL
])
def test_constraints_reject_bad_data(conn, sql, code):
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, sql)
    assert exc.value.args[0] == code


def test_defaults_applied(conn):
    run(conn, "INSERT INTO venues (venue_name, building, capacity) VALUES ('Test Hall', 'T', 10)")
    row = one(conn, "SELECT is_outdoor FROM venues WHERE venue_name = 'Test Hall'")
    assert row["is_outdoor"] == 0
    run(conn, "INSERT INTO requests (event_id, requested_by) VALUES (22, 18)")
    row = one(conn, "SELECT status, priority, request_date = CURRENT_DATE AS today FROM requests "
                    "WHERE request_id = LAST_INSERT_ID()")
    assert row == {"status": "PENDING", "priority": "NORMAL", "today": 1}


def test_unit_status_view_is_consistent(conn):
    # every unit appears exactly once and live statuses match the underlying tables
    assert one(conn, "SELECT COUNT(*) n FROM v_unit_status")["n"] == 260
    out = one(conn, "SELECT COUNT(*) n FROM v_unit_status WHERE live_status = 'CHECKED_OUT'")["n"]
    direct = one(conn, "SELECT COUNT(DISTINCT unit_id) n FROM allocations a WHERE status = 'CHECKED_OUT' AND NOT EXISTS "
                       "(SELECT 1 FROM maintenance m WHERE m.unit_id = a.unit_id AND m.status IN ('OPEN','IN_PROGRESS'))")["n"]
    assert out == direct


def test_inventory_view_totals_match(conn):
    v = one(conn, "SELECT SUM(total_units) units, SUM(total_reuses) reuses FROM v_resource_inventory")
    assert v["units"] == 260
    assert v["reuses"] == one(conn, "SELECT COUNT(*) n FROM allocations WHERE status = 'RETURNED'")["n"]


def test_available_units_function_matches_view_for_today(conn):
    # For a window far in the future only physically out / damaged / maintenance units are excluded
    row = one(conn, """SELECT fn_available_units(r.resource_id, '2030-01-01', '2030-01-02') AS fn,
                              (SELECT COUNT(*) FROM v_unit_status s WHERE s.resource_id = r.resource_id
                                  AND s.live_status IN ('AVAILABLE','RESERVED')) AS view_free
                         FROM resources r WHERE r.sku = 'AV-MIC'""")
    assert row["fn"] == row["view_free"]


def test_auto_allocate_procedure_and_double_booking_trigger(conn):
    # Robo Wars (request 20) is APPROVED with no allocations
    before = one(conn, "SELECT COUNT(*) n FROM allocations WHERE request_id = 20")["n"]
    assert before == 0
    run(conn, "CALL sp_auto_allocate(20, @n)")
    n = one(conn, "SELECT @n AS n")["n"]
    assert n > 0
    assert one(conn, "SELECT COUNT(*) n FROM allocations WHERE request_id = 20 AND status = 'RESERVED'")["n"] == n
    # never more than requested per line
    over = one(conn, "SELECT COUNT(*) n FROM v_request_fulfilment WHERE request_id = 20 "
                     "AND qty_allocated > qty_requested")["n"]
    assert over == 0
    # running again never over-allocates and never errors
    run(conn, "CALL sp_auto_allocate(20, @n2)")
    assert one(conn, "SELECT COUNT(*) n FROM v_request_fulfilment WHERE request_id = 20 "
                     "AND qty_allocated > qty_requested")["n"] == 0


def test_double_booking_blocked_for_checked_out_unit(conn):
    unit = one(conn, "SELECT a.unit_id, u.resource_id FROM allocations a JOIN resource_units u USING (unit_id) "
                     "WHERE a.status = 'CHECKED_OUT' LIMIT 1")
    rid = new_approved_request(conn, 20, [(unit["resource_id"], 5)])        # Robo Wars, January
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid, unit["unit_id"]))
    assert exc.value.args[0] == 1644 and "Double booking" in exc.value.args[1]


def test_double_booking_blocked_for_overlapping_reservation(conn):
    # a unit reserved for the Alumni Meet (12 Dec) cannot be reserved for another event on 11-13 Dec
    unit = one(conn, "SELECT a.unit_id, u.resource_id FROM allocations a JOIN resource_units u USING (unit_id) "
                     "WHERE a.request_id = 18 AND a.status = 'RESERVED' LIMIT 1")
    run(conn, "INSERT INTO events (title, event_type, dept_id, organizer_id, venue_id, start_date, end_date) "
              "VALUES ('Overlap Test', 'MEETUP', 1, 2, 2, '2026-12-11', '2026-12-13')")
    eid = one(conn, "SELECT LAST_INSERT_ID() AS id")["id"]
    rid = new_approved_request(conn, eid, [(unit["resource_id"], 1)])
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid, unit["unit_id"]))
    assert "Double booking" in exc.value.args[1]
    # ...but a non-overlapping event (January) may reserve the same unit
    rid2 = new_approved_request(conn, 21, [(unit["resource_id"], 1)])
    assert run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid2, unit["unit_id"])) == 1


def test_allocation_quantity_cannot_exceed_request(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT unit_id FROM v_unit_status WHERE resource_name = 'Steel Water Dispenser 20L' "
                    "AND live_status = 'AVAILABLE' ORDER BY unit_id LIMIT 2")
        free = [r["unit_id"] for r in cur.fetchall()]
    res = one(conn, "SELECT resource_id FROM resources WHERE sku = 'HSP-DSP'")["resource_id"]
    rid = new_approved_request(conn, 21, [(res, 1)])
    run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid, free[0]))
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid, free[1]))
    assert "already has all 1" in exc.value.args[1]


def test_procedure_rejects_unapproved_request(conn):
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "CALL sp_auto_allocate(19, @n)")  # Utsav is PENDING
    assert "APPROVED" in exc.value.args[1]


def test_allocation_requires_requested_resource_type(conn):
    wrong = one(conn, "SELECT unit_id FROM v_unit_status WHERE resource_name = 'Projector 4000lm' "
                      "AND live_status = 'AVAILABLE' LIMIT 1")
    rid = new_approved_request(conn, 21, [(1, 1)])                         # asks only for chairs
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, unit_id) VALUES (%s, %s)", (rid, wrong["unit_id"]))
    assert "not of a resource type requested" in exc.value.args[1]


def test_request_lines_frozen_after_review(conn):
    for sql in ("INSERT INTO request_items (request_id, resource_id, qty_requested) VALUES (20, 23, 1)",
                "UPDATE request_items SET qty_requested = qty_requested + 1 WHERE request_id = 20 LIMIT 1",
                "DELETE FROM request_items WHERE request_id = 20 LIMIT 1"):
        with pytest.raises(pymysql.MySQLError) as exc:
            run(conn, sql)
        assert "only change while the request is PENDING" in exc.value.args[1]
    # pending requests can still be edited
    assert run(conn, "UPDATE request_items SET qty_requested = 2 WHERE request_id = 21 AND resource_id = "
                     "(SELECT resource_id FROM (SELECT resource_id FROM request_items WHERE request_id = 21 LIMIT 1) x)") == 1


def test_history_cannot_be_rewritten(conn):
    a = one(conn, "SELECT allocation_id, unit_id FROM allocations WHERE status = 'RETURNED' LIMIT 1")
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE allocations SET unit_id = unit_id + 1 WHERE allocation_id = %s", (a["allocation_id"],))
    assert "cannot be moved" in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE resource_units SET resource_id = 2 WHERE unit_id = %s", (a["unit_id"],))
    assert "circulation history" in exc.value.args[1]
    # a unit that never circulated can still be re-typed (fixing a data-entry mistake)
    run(conn, "INSERT INTO resource_units (resource_id, owner_dept_id, asset_tag, acquired_on) "
              "VALUES (1, 1, 'TEST-NEW-1', '2026-12-01')")
    assert run(conn, "UPDATE resource_units SET resource_id = 2 WHERE asset_tag = 'TEST-NEW-1'") == 1


def test_damaged_return_opens_maintenance_and_resolution_restores_unit(conn):
    a = one(conn, "SELECT allocation_id, unit_id FROM allocations WHERE status = 'CHECKED_OUT' "
                  "AND request_id = 16 LIMIT 1")
    run(conn, "UPDATE allocations SET status = 'RETURNED', return_condition = 'DAMAGED', "
              "return_notes = 'Test crack' WHERE allocation_id = %s", (a["allocation_id"],))
    ticket = one(conn, "SELECT m.maintenance_id, m.status, m.issue, m.unit_id FROM damage_reports d "
                       "JOIN maintenance m ON m.maintenance_id = d.maintenance_id WHERE d.allocation_id = %s",
                 (a["allocation_id"],))
    assert ticket["status"] == "OPEN" and "Test crack" in ticket["issue"]
    assert ticket["unit_id"] == a["unit_id"]
    assert one(conn, "SELECT condition_state c FROM resource_units WHERE unit_id = %s", (a["unit_id"],))["c"] == "DAMAGED"
    assert one(conn, "SELECT live_status s FROM v_unit_status WHERE unit_id = %s", (a["unit_id"],))["s"] == "IN_MAINTENANCE"
    run(conn, "UPDATE maintenance SET status = 'RESOLVED', repair_cost = 450 WHERE maintenance_id = %s",
        (ticket["maintenance_id"],))
    row = one(conn, "SELECT status, resolved_on IS NOT NULL AS stamped FROM maintenance WHERE maintenance_id = %s",
              (ticket["maintenance_id"],))
    assert row == {"status": "RESOLVED", "stamped": 1}
    assert one(conn, "SELECT condition_state c FROM resource_units WHERE unit_id = %s", (a["unit_id"],))["c"] == "GOOD"
    with pytest.raises(pymysql.MySQLError):  # closed tickets cannot be reopened
        run(conn, "UPDATE maintenance SET status = 'OPEN' WHERE maintenance_id = %s", (ticket["maintenance_id"],))


def test_returning_everything_fulfils_request(conn):
    run(conn, "UPDATE allocations SET status = 'RETURNED', return_condition = 'GOOD' "
              "WHERE request_id = 16 AND status = 'CHECKED_OUT'")
    assert one(conn, "SELECT status FROM requests WHERE request_id = 16")["status"] == "FULFILLED"


def test_invalid_transitions_blocked(conn):
    a = one(conn, "SELECT allocation_id FROM allocations WHERE status = 'RETURNED' LIMIT 1")
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE allocations SET status = 'RESERVED' WHERE allocation_id = %s", (a["allocation_id"],))
    assert "Invalid allocation transition" in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE requests SET status = 'FULFILLED' WHERE request_id = 19")  # PENDING -> FULFILLED
    assert "Invalid request transition" in exc.value.args[1]


def test_cancelling_event_cascades_to_requests_and_reservations(conn):
    # Alumni Meet (event 18) has an APPROVED request with RESERVED units
    reserved = one(conn, "SELECT COUNT(*) n FROM allocations WHERE request_id = 18 AND status = 'RESERVED'")["n"]
    assert reserved > 0
    run(conn, "UPDATE events SET status = 'CANCELLED' WHERE event_id = 18")
    assert one(conn, "SELECT status FROM requests WHERE request_id = 18")["status"] == "CANCELLED"
    assert one(conn, "SELECT COUNT(*) n FROM allocations WHERE request_id = 18 AND status = 'RESERVED'")["n"] == 0
    assert one(conn, "SELECT COUNT(*) n FROM activity_log WHERE action = 'EVENT_CANCELLED' AND entity_id = 18")["n"] >= 1


def test_damage_report_integrity(conn):
    good = one(conn, "SELECT allocation_id, unit_id FROM allocations WHERE return_condition = 'GOOD' LIMIT 1")
    # every seeded DAMAGED return already has its report; free one link (rolled back after the test)
    damaged = one(conn, "SELECT a.allocation_id, a.unit_id FROM allocations a JOIN damage_reports d "
                        "USING (allocation_id) LIMIT 1")
    run(conn, "DELETE FROM damage_reports WHERE allocation_id = %s", (damaged["allocation_id"],))
    other = one(conn, "SELECT maintenance_id FROM maintenance WHERE unit_id <> %s LIMIT 1", (damaged["unit_id"],))
    with pytest.raises(pymysql.MySQLError) as exc:      # a GOOD return cannot raise a damage report
        run(conn, "INSERT INTO maintenance (unit_id, issue) VALUES (%s, 'x')", (good["unit_id"],))
        mid = one(conn, "SELECT LAST_INSERT_ID() AS id")["id"]
        run(conn, "INSERT INTO damage_reports VALUES (%s, %s)", (good["allocation_id"], mid))
    assert "DAMAGED" in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc:      # ticket must be for the same unit
        run(conn, "INSERT INTO damage_reports VALUES (%s, %s)", (damaged["allocation_id"], other["maintenance_id"]))
    assert "same unit" in exc.value.args[1] or "unit that was returned" in exc.value.args[1]
    link = one(conn, "SELECT allocation_id, maintenance_id FROM damage_reports LIMIT 1")
    with pytest.raises(pymysql.MySQLError) as exc:      # links are permanent
        run(conn, "UPDATE damage_reports SET maintenance_id = maintenance_id WHERE allocation_id = %s",
            (link["allocation_id"],))
    assert "permanent" in exc.value.args[1]
    with pytest.raises(pymysql.MySQLError) as exc:      # linked ticket stays on its unit
        run(conn, "UPDATE maintenance SET unit_id = unit_id + 1 WHERE maintenance_id = %s", (link["maintenance_id"],))
    assert "must stay on that unit" in exc.value.args[1]


def test_functional_dependencies_hold_in_data(conn):
    """Each candidate key determines its row: no duplicates on any declared candidate key."""
    checks = {
        "SELECT COUNT(*) - COUNT(DISTINCT dept_code) n FROM departments": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT email) n FROM members": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT title, start_date) n FROM events": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT sku) n FROM resources": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT asset_tag) n FROM resource_units": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT request_id, unit_id) n FROM allocations": 0,
        "SELECT COUNT(*) - COUNT(DISTINCT maintenance_id) n FROM damage_reports": 0,
    }
    for sql, expected in checks.items():
        assert one(conn, sql)["n"] == expected, sql
    # counterexamples that prove suspected dependencies are NOT functional dependencies
    assert one(conn, "SELECT COUNT(*) n FROM events e JOIN members m ON m.member_id = e.organizer_id "
                     "WHERE m.dept_id <> e.dept_id")["n"] >= 1          # organizer_id -/-> dept_id
    assert one(conn, "SELECT COUNT(*) n FROM (SELECT owner_dept_id FROM resource_units GROUP BY owner_dept_id "
                     "HAVING COUNT(DISTINCT storage_location) > 1) x")["n"] >= 1   # owner -/-> location


def test_cannot_cancel_while_units_checked_out(conn):
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE requests SET status = 'CANCELLED' WHERE request_id = 16")
    assert "checked out" in exc.value.args[1]
