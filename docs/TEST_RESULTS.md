# ReLoop – Test Results

**Run date:** 6 December 2026 · **Environment:** Windows 11, Python 3.11.9, MySQL 8.0.33 (local service
MySQL80), Flask 3.1.3, PyMySQL 1.2.4, pytest 8.4.2 · **Schema:** strict 3NF version (13 tables, 16 triggers)

## 1. Automated test suite – 82 passed, 0 failed

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

```
============================= 82 passed in 15.72s =============================
```

The complete verbose log is in [pytest_output.txt](pytest_output.txt).

Tests run against a **real MySQL database** (`reloop_test`). It is rebuilt from the five SQL files at the
start of the session and for each test module, so constraints, foreign keys, triggers, the stored function
and the procedure all run exactly as in production. Database-level tests roll back after each test.
The tests never touch the development database `reloop`.

### tests/test_database.py – 32 tests (direct SQL)

| Area | What is verified |
|---|---|
| Schema objects | 13 tables, 5 views, 16 triggers, 2 routines, exactly 17 foreign keys |
| **3NF guards** | `allocations.resource_id` and `maintenance.allocation_id` do not exist; `damage_reports` has two candidate keys (PK + UNIQUE); every declared candidate key is duplicate-free; counterexample rows prove *organiser ↛ host department* and *owner ↛ storage location* |
| Seed data | expected row counts, including 22 damage reports |
| Constraints (9 cases) | CHECK end ≥ start, CHECK dept-code regex, UNIQUE dept code, FK to a missing department, CHECK e-mail, CHECK quantity 1–500, CHECK non-negative value, FK RESTRICT on delete, NOT NULL. Each is rejected with the expected MySQL error code (3819 / 1062 / 1452 / 1451 / 1048) |
| Defaults | `is_outdoor`, `status = PENDING`, `priority = NORMAL`, `request_date = CURRENT_DATE` |
| Views and function | `v_unit_status` matches the base tables; `v_resource_inventory` totals match; `fn_available_units` agrees with the view |
| Procedure | `sp_auto_allocate` reserves units, never more than requested, is safe to re-run, refuses unapproved requests |
| **Double booking** | a unit checked out elsewhere is refused; a unit reserved for overlapping dates (Alumni Meet, 12 Dec, vs an 11–13 Dec event) is refused; the same unit **is** allowed for a non-overlapping January event |
| Allocation rules | the unit must be of a requested resource type; a request cannot receive more units than it asked for |
| Frozen / immutable data | request lines cannot be inserted, updated or deleted after review (pending ones still can); an allocation cannot move to another unit; a unit with history cannot change type (a brand-new unit can) |
| Damage workflow | damaged return → unit DAMAGED, OPEN ticket for the same unit, damage report created, live status IN_MAINTENANCE; resolving → unit GOOD and `resolved_on` stamped; closed ticket cannot reopen |
| Damage-report integrity | a GOOD return cannot be linked; a ticket for another unit cannot be linked; links are permanent; a linked ticket cannot move to another unit |
| Workflow triggers | all items returned → request FULFILLED; invalid state transitions refused; cancelling an event cancels its request and releases every reservation; cancelling a request with units still out is refused |

### tests/test_app.py – 50 tests (Flask test client → MySQL)

| Area | What is verified |
|---|---|
| Rendering | 26 pages + 8 reports return 200 with no database error |
| Theme and brand | on 12 pages: the theme toggle with an accessible label, the before-paint theme script (localStorage + `prefers-color-scheme`), the new logo, Apple touch icon, manifest and themed confirm dialog are present and the old inline favicon is gone; `/favicon.ico` is a valid ICO; all brand PNG/SVG assets are served; the manifest is served as `application/manifest+json` with a maskable icon; the Schema page serves light and dark ER diagrams, both showing `damage_reports` |
| 404 handling | unknown event, report and entity |
| SQL Lab | all 23 demo SELECT queries run; DELETE and multi-statement input are refused |
| Security | POST without CSRF token → 400 |
| CRUD | venue create → edit → delete; event create → edit → delete |
| Validation | required fields; UNIQUE, CHECK and FK violations shown as readable messages naming the constraint |
| Full workflow | create request (duplicate lines merged) → add/update/remove a line → approve → `sp_auto_allocate` reserves 8 units → check out 8 → return 1 DAMAGED (ticket auto-opened) → return 7 → request FULFILLED → resolve ticket → unit GOOD |
| Review paths | reject → resubmit → delete (ON DELETE CASCADE) |
| Business rule via UI | Tech Talk check-out is blocked while its units are still out at the ongoing expo |
| Maintenance | manual ticket creation |

## 2. Normalization migration verification

| Check | Result |
|---|---|
| Backup of the live `reloop` database before any DDL (`mysqldump --routines --triggers`) | ✔ stored in `backups/` (git-ignored); contains all tables, 11 triggers, 2 routines, 5 views |
| Rehearsal: database built from the **original** schema → `scripts/migrate_3nf.py` | ✔ lossless checks all 0; 22 of 22 ticket links moved; 1,093 of 1,093 allocations kept |
| Rehearsed copy vs a fresh build of the new schema (`scripts/compare_schemas.py`) | ✔ **identical**: 86 columns, 60 constraints, 17 FK rules, 19 CHECKs, 49 index entries, 5 views, 16 triggers, 2 routines, and the same data in all 13 tables |
| Migration of the live `reloop` database | ✔ same results; re-running the script reports "already on the 3NF schema – nothing to do" |
| Live database vs a fresh build | ✔ **identical** structure and data |
| Old vs new data, column by column | 0 allocation rows differ; every dropped `resource_id` equals its unit's resource; ticket links identical to the old `maintenance.allocation_id` values. Only intended changes: 2 event organisers and 1 requester (counterexamples) and 41 storage locations |

## 3. Manual and visual verification (in-app browser, 1440 px and 375 px)

| Check | Result |
|---|---|
| Theme toggle on the Dashboard: click → whole app switches to light instantly | ✔ background, cards, sidebar switch; `localStorage` = `light`; tooltip and `aria-label` become "Switch to dark mode" |
| Navigate to another page (Request #19) | ✔ still light |
| Toggle back to dark on the Request page, then reload | ✔ stays dark after reload (`localStorage` = `dark`) |
| First visit (no saved choice) with the OS in light mode | ✔ opens in light |
| No saved choice, OS switches to dark while the page is open | ✔ follows to dark live, without saving a preference |
| Themed confirm dialog (Cancel request) → press Cancel | ✔ dialog styled in theme, closes, nothing submitted, request still PENDING |
| Browser console | ✔ no errors |
| Phone width 375 px | ✔ logo + compact moon/sun switch visible in the top bar next to Menu (not inside the menu) |
| ER diagram, dark theme | ✔ readable dark variant shown; light variant shown in light theme |
| SQL Lab, Maintenance, Reports, Schema, Request detail in dark | ✔ readable tables, inputs, code blocks and charts |
| Favicon / touch icons | ✔ `favicon.ico` (16/32/48), SVG favicon, 180 px Apple touch icon, 192/512 and maskable 512 icons generated and served |
| Fresh screenshots | ✔ 29 PNGs in `docs/screenshots/` (all pages dark, 6 pages light, phone, brand board) |

## 4. Bugs found during this round and fixed

| Found by | Problem | Fix |
|---|---|---|
| Visual check | dark ER diagram drawn as black boxes (doubled braces made the SVG's CSS invalid) | generator fixed; a test now asserts the SVG has no `{{` and contains `damage_reports` |
| Headless rendering | Edge cannot render windows smaller than ~100 px, so 16 px icons failed | icons are rendered side by side on one canvas and cropped with a small pure-Python PNG reader/writer |
| Test design | no unlinked damaged return existed to test the damage-report trigger (all 22 are linked, as intended) | the test frees one link inside its rolled-back transaction |

## 5. Not covered / limitations

* No load or concurrency stress test. Concurrency safety relies on `SELECT … FOR UPDATE` in the procedure plus the insert trigger, as before.
* Theme switching was verified in Chromium-based browsers (Edge / the in-app browser). Firefox and Safari were not available on this machine.
* No authentication, so role-based access is not tested.
