# ReLoop – Test Results

**Run date:** 6 December 2026 · **Environment:** Windows 11, Python 3.11.9, MySQL 8.0.33 (local service
MySQL80), Flask 3.1.3, PyMySQL 1.2.4, pytest 8.4.2

## 1. Automated test suite – 71 passed, 0 failed

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

```
============================= 71 passed in 10.73s =============================
```

The complete verbose log is in [pytest_output.txt](pytest_output.txt).

Tests run against a **real MySQL database** (`reloop_test`). It is rebuilt from the five SQL files at the
start of the session and again for each test module, so CHECK constraints, foreign keys, triggers, the
stored function and the stored procedure all execute exactly as in production. Database-level tests roll
back after each test. The development database `reloop` is never touched by the tests.

### tests/test_database.py – 24 tests (direct SQL)

| Area | What is verified |
|---|---|
| Schema objects | 12 tables, 5 views, 11 triggers, 2 routines, ≥15 foreign keys exist |
| Seed data | expected row counts (8 departments, 22 events, 260 units, >1,000 allocations, ≥20 tickets) |
| Constraints (9 cases) | CHECK end ≥ start, CHECK dept-code regex, UNIQUE dept code, FK to a missing department, CHECK e-mail format, CHECK quantity 1–500, CHECK non-negative value, FK RESTRICT on delete, NOT NULL – each rejected with the expected MySQL error code (3819 / 1062 / 1452 / 1451 / 1048) |
| Defaults | `is_outdoor`, `status = PENDING`, `priority = NORMAL`, `request_date = CURRENT_DATE` |
| Views | `v_unit_status` matches the underlying tables; `v_resource_inventory` totals equal the base-table counts |
| Function | `fn_available_units` agrees with the view for a future window |
| Procedure | `sp_auto_allocate` reserves units, never more than requested, can be re-run safely, and refuses unapproved requests |
| Double booking | inserting a unit that is checked out elsewhere → `SIGNAL 45000 "Double booking blocked…"` |
| Integrity triggers | allocation unit must match the resource; maintenance unit must match its allocation |
| Workflow triggers | damaged return → unit DAMAGED + OPEN ticket + status IN_MAINTENANCE; resolving → unit GOOD + `resolved_on` stamped; closed ticket cannot reopen; all items returned → request FULFILLED |
| State machines | invalid allocation and request transitions rejected |
| Cascades | cancelling an event cancels its request and releases every reservation, and logs it; cancelling a request with units still out is refused |

### tests/test_app.py – 47 tests (Flask test client → MySQL)

| Area | What is verified |
|---|---|
| Rendering | 26 pages + 8 reports return 200 with no database error |
| 404 handling | unknown event, report and entity |
| SQL Lab | all 23 demo SELECT queries run without error; DELETE and multi-statement input are refused |
| Security | POST without CSRF token → 400 |
| API | availability JSON for an event window |
| CRUD | venue create → edit → delete; event create → edit → delete |
| Validation | required fields; UNIQUE, CHECK and FK violations shown as readable messages naming the constraint |
| Full workflow | create request (duplicate lines merged) → add/update/remove line → approve → `sp_auto_allocate` reserves 8 units → check out 8 → return 1 DAMAGED (ticket auto-opened) → return 7 → request FULFILLED → resolve ticket → unit GOOD |
| Review paths | reject → resubmit → delete (ON DELETE CASCADE removes lines) |
| Business rule via UI | Tech Talk check-out blocked while its units are still out at the ongoing expo |
| Maintenance | manual ticket creation |

## 2. Manual and visual verification

| Check | Result |
|---|---|
| `scripts/setup_db.py` on MySQL 8.0.33 | ✔ builds `reloop`: 12 tables, 5 views, 11 triggers, 2 routines, seed loaded |
| Database connectivity from Flask | ✔ |
| App started with `python app.py`, opened in a browser at 1440 px | ✔ dashboard, request, ER diagram inspected visually |
| Screenshot capture of 20 pages (headless Microsoft Edge) | ✔ `docs/screenshots/` |
| Viva demo script (docs/VIVA_GUIDE.md) replayed step by step against a fresh copy of the data | ✔ every message matched: double booking blocked; 128 reserved / 47 short; ticket auto-opened; 64 returned; ticket resolved; Tech Talk check-out then succeeds (39 units); FK blocks deleting CSE |
| Constraint counts read from `information_schema` | 12 PK, 16 FK, 10 UNIQUE, 19 CHECK, 69 NOT NULL, 22 DEFAULT columns |

## 3. Bugs found during testing and fixed

| Found by | Problem | Fix |
|---|---|---|
| UNIQUE constraint while loading seed | two SKUs produced the same asset-tag prefix (`RL-PLT-…`) | asset tags now use the full SKU (`DEC-PLT-001`) |
| MySQL error 3823 | a column used in a CHECK cannot have `ON UPDATE CASCADE` in an FK | reviewer FK changed to RESTRICT (documented in the schema) |
| Route smoke test | `lines` is a reserved word in MySQL 8 | alias renamed to `line_count` |
| Shortage report | `BIGINT UNSIGNED value is out of range` when subtracting unsigned quantities | `CAST(qty AS SIGNED)` in the view, report and procedure |
| Dashboard | Decimal ÷ float in a template | values converted to float in the meter macro |
| Seed realism | the ongoing event held 98 units and starved later events | ongoing event demand reduced; only overdue items are blocked indefinitely |

## 4. Not covered / limitations

* Mobile layout was checked only through CSS breakpoints. No screenshots were taken at phone width.
* No load or concurrency stress test was run. Concurrency safety relies on `SELECT … FOR UPDATE` in the procedure plus the insert trigger.
* There is no authentication, so role-based access is not tested.
