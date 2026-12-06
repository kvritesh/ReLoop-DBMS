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


def test_schema_objects_exist(conn):
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.tables WHERE table_schema = DATABASE() "
                     "AND table_type = 'BASE TABLE'")["n"] == 12
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.views WHERE table_schema = DATABASE()")["n"] == 5
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.triggers WHERE trigger_schema = DATABASE()")["n"] == 11
    assert one(conn, "SELECT COUNT(*) n FROM information_schema.routines WHERE routine_schema = DATABASE()")["n"] == 2
    fks = one(conn, "SELECT COUNT(*) n FROM information_schema.referential_constraints "
                    "WHERE constraint_schema = DATABASE()")["n"]
    assert fks >= 15


def test_seed_counts(test_db):
    assert test_db["departments"] == 8
    assert test_db["events"] == 22
    assert test_db["resource_units"] == 260
    assert test_db["allocations"] > 1000
    assert test_db["maintenance"] >= 20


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
    # running again allocates nothing new for lines already covered and never errors
    run(conn, "CALL sp_auto_allocate(20, @n2)")
    # trying to reserve a unit that is checked out elsewhere must be blocked by the trigger
    unit = one(conn, "SELECT unit_id, resource_id FROM allocations WHERE status = 'CHECKED_OUT' LIMIT 1")
    run(conn, "INSERT IGNORE INTO request_items (request_id, resource_id, qty_requested) VALUES (20, %s, 1)",
        (unit["resource_id"],))
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, resource_id, unit_id) VALUES (20, %s, %s)",
            (unit["resource_id"], unit["unit_id"]))
    assert exc.value.args[0] == 1644 and "Double booking" in exc.value.args[1]


def test_procedure_rejects_unapproved_request(conn):
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "CALL sp_auto_allocate(19, @n)")  # Utsav is PENDING
    assert "APPROVED" in exc.value.args[1]


def test_allocation_requires_matching_resource(conn):
    wrong = one(conn, "SELECT unit_id FROM v_unit_status WHERE resource_name = 'Projector 4000lm' "
                      "AND live_status = 'AVAILABLE' LIMIT 1")
    run(conn, "INSERT IGNORE INTO request_items (request_id, resource_id, qty_requested) VALUES (20, 1, 1)")
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO allocations (request_id, resource_id, unit_id) VALUES (20, 1, %s)", (wrong["unit_id"],))
    assert "does not belong" in exc.value.args[1]


def test_damaged_return_opens_maintenance_and_resolution_restores_unit(conn):
    a = one(conn, "SELECT allocation_id, unit_id FROM allocations WHERE status = 'CHECKED_OUT' "
                  "AND request_id = 16 LIMIT 1")
    run(conn, "UPDATE allocations SET status = 'RETURNED', return_condition = 'DAMAGED', "
              "return_notes = 'Test crack' WHERE allocation_id = %s", (a["allocation_id"],))
    ticket = one(conn, "SELECT maintenance_id, status, issue FROM maintenance WHERE allocation_id = %s",
                 (a["allocation_id"],))
    assert ticket["status"] == "OPEN" and "Test crack" in ticket["issue"]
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


def test_maintenance_unit_must_match_allocation(conn):
    a = one(conn, "SELECT allocation_id, unit_id FROM allocations WHERE status = 'RETURNED' LIMIT 1")
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "INSERT INTO maintenance (unit_id, allocation_id, issue) VALUES (%s, %s, 'mismatch')",
            (a["unit_id"] % 250 + 1, a["allocation_id"]))
    assert "does not match" in exc.value.args[1]


def test_cannot_cancel_while_units_checked_out(conn):
    with pytest.raises(pymysql.MySQLError) as exc:
        run(conn, "UPDATE requests SET status = 'CANCELLED' WHERE request_id = 16")
    assert "checked out" in exc.value.args[1]
