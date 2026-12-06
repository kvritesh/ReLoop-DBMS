# ReLoop – Event Resource Circulation System

**DBMS Mini Project Report** · 5th Semester B.Tech, Department of Computer Science and Engineering
**Technologies:** Python 3.11, Flask 3.1, MySQL 8.0, PyMySQL, HTML/CSS/JavaScript, pytest

> Team members, roll numbers, coordinator and guide: *(fill in)*

---

## 1. Abstract

College departments run dozens of events every semester, and each one rents chairs and sound systems
or buys single-use banners, thermocol backdrops, cut flowers and plastic bottles, often while identical
items sit unused in another department's store room. **ReLoop** is a database-driven web application
that turns everything the campus owns into one shared, tracked pool. Organisers request resources for
an event; coordinators approve; a stored procedure allocates specific physical units; the store checks
them out and inspects them on return; damage automatically opens a maintenance ticket. Every reuse is
measured, so the system can show how much spending and disposable waste the campus has avoided. The
sample semester contains 22 events, 260 tagged units and 1,093 allocations, which together recorded
864 reuses worth ₹2.78 lakh in avoided spending and about 406 kg of avoided waste.

## 2. Problem statement

1. There is no single view of which reusable items exist, where they are, or who has them.
2. Requests arrive by phone or WhatsApp and the same item gets promised to two overlapping events.
3. Items come back damaged with no record of who borrowed them, and nobody knows what repairs cost.
4. Without data, departments keep renting or buying, and the sustainability benefit of sharing is invisible.

## 3. Objectives

* Design a normalised (3NF) relational database for resources, units, events, requests and circulation.
* Enforce business rules **inside the database** (constraints, triggers, procedure) so that double booking
  and inconsistent states are impossible from any client.
* Provide full CRUD through a clean web interface, plus the operational workflow
  (request → approve → allocate → check out → return → maintain).
* Demonstrate joins, aggregate functions, nested queries, views and meaningful reports on realistic data.

## 4. Scope and users

| Role | What they do in ReLoop |
|---|---|
| Event organiser | Creates events, submits multi-line resource requests and sees live availability |
| Department coordinator / admin | Approves or rejects requests |
| Storekeeper | Runs auto-allocation, checks units out, records returns and condition, handles maintenance |
| Management | Reads dashboards and reports on utilisation, savings, damage and sharing |

Authentication is out of scope (see §11). The acting person is selected in each form and stored as a foreign key.

## 5. System architecture

```
Browser (HTML/CSS, small JS)  ──HTTP──▶  Flask blueprints (reloop/routes/*)
                                             │  parameterised SQL (PyMySQL)
                                             ▼
                                MySQL 8: 13 tables · 5 views · 16 triggers
                                         1 function · 1 stored procedure
```

* **No ORM.** Every screen runs visible SQL, which keeps the database central and easy to explain.
* **Business rules live in MySQL.** Flask issues the statement and shows MySQL's verdict. For example a
  trigger's `SIGNAL` message such as *"Double booking blocked: unit AV-MIC-004 is checked out or already
  reserved for overlapping dates"* reaches the user unchanged.
* Each HTTP request uses one connection and an explicit transaction: commit on success, rollback on any error.
* State-changing forms carry a CSRF token. Generic CRUD builds SQL only from whitelisted column names.

## 6. Database design

The full design is in **[DATABASE_DESIGN.md](DATABASE_DESIGN.md)**. A summary follows.

### 6.1 ER diagram

![ER diagram](er_diagram.svg)

13 entities and 17 relationships. Two many-to-many relationships are resolved by associative tables:
*request ↔ resource* by `request_items` (a weak entity with composite PK), and *request ↔ physical
unit* by `allocations`. The optional one-to-one *damaged return ↔ repair ticket* is stored in `damage_reports`.

### 6.2 Relational schema (keys only)

| Table | Primary key | Foreign keys |
|---|---|---|
| departments | dept_id | – |
| members | member_id | dept_id |
| venues | venue_id | – |
| events | event_id | dept_id, organizer_id → members, venue_id |
| categories | category_id | – |
| resources | resource_id | category_id |
| resource_units | unit_id | resource_id, owner_dept_id → departments |
| requests | request_id | event_id, requested_by → members, reviewed_by → members |
| request_items | (request_id, resource_id) | request_id, resource_id |
| allocations | allocation_id | request_id → requests, unit_id → resource_units |
| maintenance | maintenance_id | unit_id |
| damage_reports | allocation_id (and UNIQUE maintenance_id) | allocation_id, maintenance_id |
| activity_log | log_id | – (audit table) |

Constraints: 13 PRIMARY KEY, 17 FOREIGN KEY, 11 UNIQUE, 19 CHECK, NOT NULL on 70 columns and DEFAULT on 22.

### 6.3 Normalization

* **1NF:** The old spreadsheet cell "40 chairs, 10 tables, 2 projectors" becomes one `request_items` row
  per resource and one `allocations` row per physical unit. All values are atomic and every table has a PK.
* **2NF:** In `request_items (request_id, resource_id)`, `qty_requested` depends on the whole key, while
  resource and request attributes live in their own tables, so there are no partial dependencies.
* **3NF / BCNF:** every determinant in every table is a candidate key. A formal audit (full proof in
  [NORMALIZATION.md](NORMALIZATION.md)) removed two genuine transitive dependencies from the first design:
  `allocations.resource_id` (`unit_id → resource_id`) and `maintenance.allocation_id` (`allocation_id → unit_id`,
  now the separate relation `damage_reports`). It also added counterexample rows proving two suspected
  dependencies false. The live database was converted in place by a lossless migration, verified to be
  identical to a fresh build. Live status and totals are computed in views, never stored.

## 7. Implementation

### 7.1 Modules

| Module | Main SQL |
|---|---|
| Dashboard | KPI scalar sub-queries over views, monthly `GROUP BY`, shortage detection with `fn_available_units` |
| Events | filtered SELECT on `v_event_overview`; INSERT / UPDATE / DELETE; status UPDATE that fires `trg_events_after_update` |
| Requests | transactional INSERT of header and lines; UPDATE/DELETE of lines; review UPDATE; `CALL sp_auto_allocate` |
| Circulation | single-table UPDATEs of `allocations` whose triggers update units, open maintenance and close requests |
| Maintenance | INSERT / UPDATE / DELETE tickets; triggers restore or retire units |
| Inventory | `v_resource_inventory`, `v_unit_status`, per-unit history joins |
| Directory | generic CRUD for departments, members, venues and categories |
| Reports | 8 analytical queries (§8) |
| SQL Lab | runs `database/demo_queries.sql` in `START TRANSACTION READ ONLY` |
| Schema | reads `information_schema` (tables, columns, FKs, CHECKs, views, triggers, routines) |

### 7.2 Smart allocation (stored procedure)

`sp_auto_allocate(request_id, OUT allocated)` validates that the request is APPROVED, locks candidate units
with `SELECT … FOR UPDATE`, and then reserves units for every line in **one** `INSERT … SELECT`. A
`ROW_NUMBER() OVER (PARTITION BY resource_id ORDER BY …)` window ranks free units:

1. **Locality.** Units owned by the event's own department come first, so fewer items have to move.
2. **Wear-levelling.** Least-used units come next, so wear spreads evenly across the pool.
3. **Condition.** NEW, then GOOD, then FAIR.

Only the top *still-needed* units per line are inserted. The procedure never double-books, because
trigger `trg_allocations_before_insert` re-checks each row.

### 7.3 Triggers as the workflow engine

Returning a unit is one `UPDATE allocations SET status='RETURNED', return_condition=…`. Triggers then:
validate the state transition, stamp `returned_on`, copy the condition to the unit, open a maintenance ticket
if the unit is DAMAGED, mark the request FULFILLED once nothing is outstanding, and write the audit log.
Cancelling an event cascades through requests to reservations in the same way.

### 7.4 User interface and brand

* **Dark and light themes** share one layout and are built from CSS design tokens. Dark is a deep
  charcoal palette with an emerald accent. A sun/moon switch at the top of the sidebar is always visible:
  it stays in the top bar on phones, never inside the menu. It switches every page instantly, remembers the
  choice in `localStorage`, and on a first visit follows the operating-system theme. Charts, tables, inputs,
  native dropdowns (`color-scheme`), notifications, a themed confirmation dialog and a dark ER diagram are
  all covered.
* **Brand:** the *loop-box* logo is an isometric equipment crate whose outline is one continuous loop ending
  in an arrow, standing for resources that keep circulating. It is produced as SVG from one geometry
  (`scripts/make_brand_assets.py`) and used for the sidebar, the SVG favicon, `favicon.ico` (16/32/48), the
  Apple touch icon and the web-app manifest icons.

## 8. Reports

| # | Report | Question answered | SQL concepts |
|---|---|---|---|
| R1 | Resource utilisation | How intensively is each type used over a period? | derived table, DATEDIFF clipping, NULLIF |
| R2 | Sustainability impact | Waste and spend avoided per category, with total | view, `GROUP BY … WITH ROLLUP`, `GROUPING()` |
| R3 | Department scorecard | Who benefits most, and who damages most? | view, `RANK() OVER` |
| R4 | Cross-department circulation | Whose items are used at whose events? | same table joined twice, 7 tables |
| R5 | Idle assets | What has not moved in N days? | correlated `NOT EXISTS` |
| R6 | Shortage forecast | What cannot be covered for upcoming events? | stored function, `HAVING` |
| R7 | Damage and repair hotspots | What breaks, what does it cost, how long is the fix? | COUNT, SUM, AVG, MIN, MAX |
| R8 | Payback | Has buying reusable items paid off? | arithmetic on aggregates, CASE |

The SQL demonstration file `database/demo_queries.sql` has 23 runnable queries: 5 join types, aggregates,
6 kinds of nested query, the 5 views, the function, window functions, UNION ALL and the data dictionary.
It also has 6 DML examples.

## 9. Testing

The suite has 82 automated tests (pytest) and runs against a real MySQL database, `reloop_test`, rebuilt
from the SQL files, so constraints, triggers and procedures are exercised for real. All 82 pass.
See [TEST_RESULTS.md](TEST_RESULTS.md).

* **Database tests (32):** object counts; 3NF regression guards (removed columns, candidate keys, counterexample FDs); 9 constraint violations (CHECK, UNIQUE, FK, NOT NULL, FK RESTRICT); double booking (checked-out and overlapping); quantity limit; requested type; frozen lines; immutable history; damage-report integrity;
  defaults; view consistency; the function; the procedure; double-booking rejection; damaged return → maintenance
  → resolution; automatic FULFILLED; invalid state transitions; event-cancellation cascade.
* **Application tests (50):** every page and report renders; theme toggle, logo, favicon, touch icon and manifest on every page; all demo queries run; SQL Lab refuses writes;
  CSRF is enforced; CRUD cycles; constraint messages appear in forms; the complete circulation workflow end to end.

## 10. Results

* The pool of 258 active units has served 15 events so far (21 events have requests) and recorded 864 reuses.
* Spend avoided: ₹2,77,810 against renting or buying single-use alternatives. Waste avoided: 405.9 kg.
* 631 of the 864 reuses (73%) were units owned by a *different* department from the one hosting the event
  (report R4). That is the core argument for a shared pool.
* The shortage forecast flags that the 2,500-person annual fest needs more chairs, speakers and radios
  than the pool can supply on its dates, weeks before the event.

## 11. Limitations and future work

* No authentication or role-based access. Next step: login with organiser, coordinator and storekeeper roles.
* Booking is at day granularity, not hourly.
* The sample data is static, with reference date 6 December 2026.
* Future work: QR-code asset tags scanned at check-out, email reminders for overdue returns, and
  procurement suggestions computed from repeated shortages.

## 12. Conclusion

ReLoop shows that a well-designed relational database is more than storage. The constraints, views,
triggers and stored procedure encode the real rules of a shared-resource service, so data stays consistent
whichever client changes it. The reports turn routine circulation records into evidence of savings,
accountability and sustainability.

## Appendix – Screenshots

| | |
|---|---|
| ![Dashboard (dark)](screenshots/01_dashboard.png) | ![Dashboard (light)](screenshots/light_01_dashboard.png) |
| ![Request](screenshots/08_request_checked_out.png) | ![Brand](screenshots/23_brand.png) |
| ![Resources](screenshots/04_resources.png) | ![Circulation](screenshots/10_circulation_desk.png) |
| ![Report](screenshots/14_report_sharing.png) | ![SQL Lab](screenshots/16_sql_lab.png) |
