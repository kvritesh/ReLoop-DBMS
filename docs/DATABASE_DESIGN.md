# ReLoop – Database Design

**Database:** MySQL 8.0 (InnoDB, utf8mb4) · **Schema files:** `database/01_schema.sql … 05_procedures.sql`
· **Normalization proof:** [NORMALIZATION.md](NORMALIZATION.md)

ReLoop answers one question for a campus: *how do we share event resources between departments
instead of renting or buying single-use items for every event?* The database tracks the shared pool
of physical items, who asks for them, who gets which unit for which dates, what condition they come
back in, what repairs cost, and how much money and waste each reuse avoids.

![ER diagram](er_diagram.svg)

---

## 1. Entities (13)

| # | Entity | Type | Purpose |
|---|--------|------|---------|
| 1 | `departments` | strong | Academic departments and student bodies. They host events and contribute units to the pool. |
| 2 | `members` | strong | People: organisers, coordinators (reviewers), storekeepers, admins. |
| 3 | `venues` | strong | Places where events are held. |
| 4 | `events` | strong | A dated event hosted by a department, run by an organiser, at a venue. |
| 5 | `categories` | strong | Groups of resource types (Furniture, Audio & Visual, …). |
| 6 | `resources` | strong | The catalogue: a *type* of item (e.g. "Wireless Microphone") with its replacement value, the cost avoided per reuse and the waste avoided per reuse. |
| 7 | `resource_units` | strong | One physical, asset-tagged item (e.g. `AV-MIC-004`). |
| 8 | `requests` | strong | An organiser's request for resources for an event, with a review workflow. |
| 9 | `request_items` | **weak** (composite PK) | The lines of a request: which resource and how many. |
| 10 | `allocations` | associative | A specific unit assigned to a request, with its check-out / return lifecycle. |
| 11 | `maintenance` | strong | Repair tickets for a unit (auto-opened on damaged return, or manual). |
| 12 | `damage_reports` | associative (1:1) | Records which damaged return raised which ticket. |
| 13 | `activity_log` | audit | Append-only history written by triggers. No foreign keys, by design. |

## 2. Relationships (17)

| Relationship | Cardinality | Implemented by |
|---|---|---|
| department **employs** member | 1 : N | `members.dept_id → departments` |
| department **hosts** event | 1 : N | `events.dept_id → departments` |
| member **organises** event | 1 : N | `events.organizer_id → members` |
| venue **holds** event | 1 : N | `events.venue_id → venues` |
| event **needs** request | 1 : N | `requests.event_id → events` |
| member **submits** request | 1 : N | `requests.requested_by → members` |
| member **reviews** request | 1 : N (optional) | `requests.reviewed_by → members` (NULL while pending) |
| request **contains** request_item | 1 : N | `request_items.request_id → requests` (ON DELETE CASCADE) |
| resource **is requested as** request_item | 1 : N | `request_items.resource_id → resources` |
| request **receives** allocation | 1 : N | `allocations.request_id → requests` (ON DELETE CASCADE) |
| unit **is assigned in** allocation | 1 : N | `allocations.unit_id → resource_units` |
| category **groups** resource | 1 : N | `resources.category_id → categories` |
| resource **is stocked as** unit | 1 : N | `resource_units.resource_id → resources` |
| department **contributes** unit | 1 : N | `resource_units.owner_dept_id → departments` |
| unit **is repaired in** maintenance | 1 : N | `maintenance.unit_id → resource_units` |
| allocation **is reported in** damage_report | 1 : 0..1 | `damage_reports.allocation_id → allocations` (PK) |
| maintenance **is raised by** damage_report | 1 : 0..1 | `damage_reports.maintenance_id → maintenance` (UNIQUE) |

Many-to-many relationships are resolved by associative tables: *request ↔ resource* by
`request_items`, and *request ↔ physical unit* by `allocations`. The optional one-to-one
*damaged return ↔ repair ticket* is stored in `damage_reports`, so no table needs a nullable foreign key for it.

## 3. Relational schema

Notation: **bold** = primary key, *italic* = foreign key, UQ = unique, CK = check, DF = default.

```
departments    (**dept_id**, dept_code UQ CK, dept_name UQ, building, created_at DF)
members        (**member_id**, *dept_id*, full_name, email UQ CK, phone CK, role DF, is_active DF, created_at DF)
venues         (**venue_id**, venue_name UQ, building, capacity CK, is_outdoor DF)
events         (**event_id**, title, event_type, *dept_id*, *organizer_id*, *venue_id*, start_date, end_date,
                expected_attendance DF CK, status DF, description, created_at DF)
                UQ(title, start_date); CK end_date >= start_date; CK duration <= 15 days
categories     (**category_id**, category_name UQ, description)
resources      (**resource_id**, *category_id*, resource_name UQ, sku UQ, unit_value CK, single_use_cost CK,
                waste_per_use_kg CK, description)
resource_units (**unit_id**, *resource_id*, *owner_dept_id*, asset_tag UQ, condition_state DF, acquired_on,
                storage_location DF, notes)
requests       (**request_id**, *event_id*, *requested_by*, request_date DF, priority DF, status DF,
                *reviewed_by*, reviewed_on, review_note)
                CK reviewed_by required unless PENDING/CANCELLED; CK reviewed_on >= request_date
request_items  (***request_id***, ***resource_id***, qty_requested CK 1..500, purpose)
allocations    (**allocation_id**, *request_id*, *unit_id*, status DF, allocated_on DF,
                checked_out_on, returned_on, return_condition, return_notes)
                UQ(request_id, unit_id); CK returned ⇒ returned_on and return_condition present;
                CK returned_on >= checked_out_on
maintenance    (**maintenance_id**, *unit_id*, issue, reported_on DF, status DF, repair_cost DF CK, resolved_on)
                CK resolved_on >= reported_on; CK closed ⇒ resolved_on present
damage_reports (***allocation_id***, *maintenance_id* UQ)
activity_log   (**log_id**, entity_type, entity_id, action, details, logged_at DF)
```

### Constraint summary (read from `information_schema`)

| Kind | Count | Examples |
|---|---|---|
| PRIMARY KEY | 13 | one per table; `request_items` has a composite PK |
| FOREIGN KEY | 17 | every relationship in §2 |
| UNIQUE | 11 | `dept_code`, `email`, `sku`, `asset_tag`, `(title, start_date)`, `(request_id, unit_id)`, `damage_reports.maintenance_id` |
| CHECK | 19 | `ck_event_dates`, `ck_item_qty`, `ck_member_email`, `ck_dept_code` (regex), `ck_alloc_returned` |
| NOT NULL | 70 columns | every identifying or required attribute |
| DEFAULT | 22 columns | `status = 'PLANNED'`, `request_date = CURRENT_DATE`, `condition_state = 'GOOD'` |

Referential actions are deliberate. **RESTRICT** protects history: you cannot delete a department
that has events. **CASCADE** removes a request's lines and allocations with the request, and a
damage report with its allocation or ticket.

## 4. Normalization (summary)

The full table-by-table proof, with candidate keys, functional dependencies and anomaly analysis,
is in **[NORMALIZATION.md](NORMALIZATION.md)**. In short:

* **1NF:** the old "40 chairs, 10 tables, 2 projectors" spreadsheet cell becomes one `request_items` row per resource and one `allocations` row per physical unit. All values are atomic and every table has a key.
* **2NF:** in `request_items (request_id, resource_id)`, both non-key attributes need the whole composite key.
* **3NF / BCNF:** every determinant in every table is a candidate key. The audit removed two real
  transitive dependencies: `allocations.resource_id` (via `unit_id → resource_id`) and
  `maintenance.allocation_id` (via `allocation_id → unit_id`, now in `damage_reports`). It also proved two
  suspected dependencies false with counterexample rows (organiser ↛ host department,
  owner ↛ storage location). Live status and all totals are derived in views, never stored.

## 5. Views (5)

| View | What it provides | SQL features |
|---|---|---|
| `v_unit_status` | Every unit with its **live status**, times used and last use | 3 correlated `EXISTS` sub-queries in a `CASE`, scalar sub-queries |
| `v_resource_inventory` | Stock position, reuses, waste and cost avoided per resource type | view on a view, `LEFT JOIN`, conditional `SUM` |
| `v_event_overview` | Event + host + venue + organiser + % of demand covered | 4 joins + 2 aggregated derived tables |
| `v_request_fulfilment` | Requested vs allocated per request line, with shortfall (resource read through the unit) | nested `LEFT JOIN (a JOIN u) ON …`, `GROUP BY` |
| `v_department_impact` | Reuses, savings and damage rate per department | chain of `LEFT JOIN`s, scalar sub-query |

## 6. Triggers (16), function and procedure

No trigger synchronises duplicated data; the schema stores each fact once. Triggers enforce
**cross-table business rules** and the workflow.

| Trigger | Rule |
|---|---|
| `trg_allocations_before_insert` | request APPROVED; unit's type is one of the request's lines; request not over-allocated; unit not damaged, retired or in repair; **no double booking** (overlapping reservation or unit still checked out) |
| `trg_allocations_after_insert` | audit log |
| `trg_allocations_before_update` | an allocation cannot move to another unit/request; state machine RESERVED → CHECKED_OUT/CANCELLED, CHECKED_OUT → RETURNED; timestamps; return condition required |
| `trg_allocations_after_update` | copy return condition to unit; **DAMAGED → open ticket + damage report**; mark request FULFILLED when everything is back |
| `trg_damage_reports_before_insert` | only a DAMAGED return; ticket must be for the same unit |
| `trg_damage_reports_before_update` | damage reports are permanent |
| `trg_maintenance_after_insert` | audit log |
| `trg_maintenance_before_update` | closed tickets cannot reopen; linked ticket stays on its unit; stamp `resolved_on` |
| `trg_maintenance_after_update` | RESOLVED → unit GOOD; WRITTEN_OFF → unit RETIRED |
| `trg_requests_before_update` | request state machine; stamp review date; cannot cancel while units are out |
| `trg_requests_after_update` | cancelling releases reservations; audit log |
| `trg_events_after_update` | cancelling an event cancels its open requests and releases their units |
| `trg_request_items_before_insert/update/delete` | lines are frozen once the request leaves PENDING |
| `trg_resource_units_before_update` | a unit with circulation history cannot change resource type |
| `fn_available_units(resource, start, end)` | units free for a date window |
| `sp_auto_allocate(request, OUT n)` | smart allocation: one `INSERT … SELECT` with `ROW_NUMBER() OVER (PARTITION BY resource …)` ranked **own department → least used → best condition**; `SELECT … FOR UPDATE` row locks |

## 7. Mapping to the university requirements

| Requirement | Minimum | ReLoop |
|---|---|---|
| Entities | 5 | **13** |
| Relationships | 4 | **17** |
| Primary keys | every table | ✔ 13 (one composite) |
| Foreign keys | where relationships exist | ✔ 17 |
| Constraints | NOT NULL, UNIQUE, CHECK, DEFAULT | ✔ 70 NOT NULL, 11 UNIQUE, 19 CHECK, 22 DEFAULT |
| Normalization | 3NF | ✔ 3NF and BCNF – [NORMALIZATION.md](NORMALIZATION.md) |
| INSERT / UPDATE / DELETE / SELECT | all | ✔ through every form in the app; examples D1–D6 in `demo_queries.sql` |
| Joins | 3 types | ✔ INNER, LEFT, RIGHT, SELF, 7-table multi-join (Q1–Q5) |
| Aggregates | COUNT, SUM, AVG, MIN, MAX | ✔ Q6–Q8; reports R2, R7 |
| Nested queries | 2 | ✔ 6 kinds (scalar, IN, NOT EXISTS, correlated, derived table, ALL) – Q9–Q14 |
| Views | 2 | ✔ 5 |
| Reports | 3 | ✔ 8 in the app |
| Extra | – | 16 triggers, stored function and procedure, window functions, `WITH ROLLUP`, `UNION ALL`, transactions, lossless migration script |
