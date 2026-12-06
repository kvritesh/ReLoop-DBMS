# ReLoop – Demo Script and Viva Guide

## Before the demo (2 minutes)

```powershell
cd C:\Users\kvrit\OneDrive\Documents\ReLoop
```

```powershell
.\.venv\Scripts\python.exe scripts\setup_db.py
```

```powershell
.\.venv\Scripts\python.exe app.py
```

Open <http://127.0.0.1:5000>. `setup_db.py` resets the data, so every step below behaves exactly as described.

## The one-sentence pitch

> "Departments keep renting chairs and buying single-use banners and plastic bottles for every event.
> ReLoop turns everything the campus already owns into one shared pool and uses the database to decide
> who gets which physical item, prevent double booking, track damage, and prove how much money and
> waste reuse has saved."

## Demo path (about 10 minutes)

| # | Click | What to say |
|---|---|---|
| 1 | **Dashboard** | "Every number is a live SQL query on views. 864 reuses have avoided ₹2.78 lakh of spending and about 406 kg of disposable waste. The pool bar comes from `v_unit_status`, which *derives* each unit's status, so it is never stored and can never be wrong." Point at *Needs attention*: overdue walkie-talkies and predicted shortages. |
| 2 | **Schema** (sidebar) | Show the ER diagram: 13 entities, 17 relationships. Scroll to show PK / FK / UQ / CK badges read live from `information_schema`, plus the 5 views, 16 triggers and 2 routines. Click the **Dark / Light** switch at the top of the sidebar: the whole app, including the ER diagram, changes theme instantly and remembers your choice. |
| 3 | **Events → Utsav 2026** | Fest of 2,500 people, 16 resource lines, 0% covered so far. Click its request. |
| 4 | **Request #19** | "Free in window" is the stored function `fn_available_units()` computed for 18–20 Dec. Red numbers = the pool cannot cover it. Choose reviewer **Dr. Kiran Bhat**, click **Approve** (a trigger stamps `reviewed_on`). |
| 5 | **Auto-allocate units** | Runs `CALL sp_auto_allocate(19, @n)`. Expected: "reserved 128 unit(s). 47 unit(s) are still short" – the pool genuinely cannot cover a 2,500-person fest, which the *Shortage forecast* report predicted. Scroll: each unit shows its owner department – "borrowed" = cross-department sharing. Ranking: own department → least used → best condition, via `ROW_NUMBER() OVER (PARTITION BY resource_id …)`. |
| 6 | **Double booking proof** – open **Request #17** (Tech Talk, 10 Dec) and click **Check out all reserved** | Refused: "Blocked by database rule: Unit has not been returned from its previous event yet". Its units are still out at the Design Thinking Expo. The rule lives in a MySQL trigger, not in Python. |
| 7 | **Circulation desk → Design Thinking Expo → Record returns** | Return one unit as **Damaged** with a note: "a maintenance ticket was opened automatically (trigger)". Then **Return all as GOOD**: 64 units back, and the request turns **Fulfilled** by itself (trigger). Now go back to Request #17 and check out again – it succeeds (39 units). |
| 8 | **Maintenance** | The new ticket is at the top. Set **Resolved**, cost 400, Save: "Unit restored to GOOD condition (trigger)". |
| 9 | **Constraint proof** | **Events → New event**, set end date before start date → message names `CHECK ck_event_dates`. **Directory → Departments → Delete CSE** → blocked by the foreign key. |
| 10 | **Reports** | R4 *Cross-department circulation* (same table joined twice), R6 *Shortage forecast* (function + HAVING), R2 *Impact* (`WITH ROLLUP`), R3 *Department scorecard* (`RANK()`). Each page shows its SQL. |
| 11 | **SQL Lab** | Click through Q1–Q5 (joins), Q6 (all five aggregates), Q9–Q14 (nested queries), Q15–Q19 (views). If the examiner asks for something, type a SELECT and run it. |

## Where each requirement is visible

| Requirement | Show |
|---|---|
| ≥5 entities, ≥4 relationships | Schema page / `docs/er_diagram.svg` (12 / 16) |
| PK, FK, NOT NULL, UNIQUE, CHECK, DEFAULT | Schema page badges; `database/01_schema.sql` |
| Normalization to 3NF | `docs/DATABASE_DESIGN.md` §4 |
| INSERT / UPDATE / DELETE / SELECT | Any form: new venue, edit event, delete request line, every list |
| 3+ joins | SQL Lab Q1–Q5 (INNER, LEFT, RIGHT, SELF, 7-table) |
| Aggregates | SQL Lab Q6–Q8; Reports R2, R7 |
| 2+ nested queries | SQL Lab Q9–Q14 (6 kinds) |
| 2+ views | 5 views; SQL Lab Q15–Q19 |
| 3+ reports | 8 reports |

## Likely viva questions

**Q: Why is `request_items` a separate table?**
A request needs many resources and a resource appears in many requests – a many-to-many relationship.
`request_items` resolves it. Its primary key is composite `(request_id, resource_id)`, so the same
resource cannot appear twice on one request.

**Q: Show me 2NF in your schema.**
In `request_items`, `qty_requested` depends on the whole key. `resource_name` would depend only on
`resource_id` (a partial dependency), so it lives in `resources`.

**Q: Show me 3NF.**
`events` stores `dept_id`, not the department name, because `event_id → dept_id → dept_name` would be
transitive. Unit status is not stored at all – it is derived in a view.

**Q: Is anything not in 3NF?**
No. Every table is in 3NF, and in fact BCNF: every determinant is a candidate key. An audit found two real
violations in the first version, and both were removed (see `docs/NORMALIZATION.md`):
`allocations.resource_id` (because `unit_id → resource_id`, the chain `allocation_id → unit_id → resource_id`
was transitive), and `maintenance.allocation_id` (chain `maintenance_id → allocation_id → unit_id`). The ticket
link now lives in the two-column table `damage_reports`, where both columns are candidate keys.

**Q: Then how do you make sure an allocated unit is what the request asked for?**
That is a cross-table business rule, not a dependency inside one table, so no normal form can express it.
Trigger `trg_allocations_before_insert` checks that the unit's resource type is one of the request's lines and
that the request is not over-allocated. No trigger copies or synchronises duplicated data.

**Q: Show me a dependency that looks real but isn't.**
In the data, does the organiser decide the host department? No: *Blood Donation Drive* is hosted by SAC but
organised by Vikram Singh from CE. Does the owner decide where a unit is stored? No: 41 units owned by
departments are kept in the Central Store. Counterexample rows prove these are not functional dependencies.

**Q: How do you prevent double booking?**
Three layers: (1) the function and procedure only pick free units; (2) trigger
`trg_allocations_before_insert` rejects a unit that is reserved for overlapping dates or still checked out
(`SIGNAL SQLSTATE '45000'`); (3) the procedure locks candidate rows with `SELECT … FOR UPDATE`, so two
simultaneous allocations queue up instead of both succeeding.

**Q: Difference between a view and a table?**
A view stores a query, not data. `v_unit_status` is recomputed on every read, so it is always consistent
with allocations and maintenance.

**Q: Why triggers instead of Python checks?**
Rules in the database apply to every client – the app, MySQL Workbench, a script. The demo shows MySQL
itself rejecting an invalid change.

**Q: What does `ON DELETE CASCADE` do here?**
Deleting a request deletes its lines (`request_items`). Elsewhere `RESTRICT` protects history (you cannot
delete a department that has events) and `SET NULL` keeps a maintenance ticket if its allocation goes.

**Q: Correlated vs non-correlated subquery?**
Q9 (`unit_value > (SELECT AVG…)`) runs once. Q12 refers to the outer `e.event_id`, so it is evaluated
for every event row.

**Q: How is "waste avoided" calculated?**
Each resource type stores `waste_per_use_kg` (for example a fabric backdrop replaces about 14 kg of
flex). Every RETURNED allocation is one reuse, so waste avoided = Σ waste_per_use_kg over returned
allocations. The same works for `single_use_cost` → spend avoided.

**Q: How would you scale this?**
Indexes already exist on status and date columns used in WHERE clauses. Next steps would be
authentication with roles, partitioning `activity_log` by month, and QR-code asset tags for check-out.

## If something goes wrong

* **"Database unavailable"** → MySQL service not running or wrong `.env` password. Start the *MySQL80* service.
* **Data looks different from this guide** → run `scripts\setup_db.py` again to reset.
* **Port 5000 busy** → `$env:PORT=5050; .\.venv\Scripts\python.exe app.py`
