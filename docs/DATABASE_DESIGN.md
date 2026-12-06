# ReLoop – Database Design

**Database:** MySQL 8.0 (InnoDB, utf8mb4) · **Schema files:** `database/01_schema.sql … 05_procedures.sql`

ReLoop answers one question for a campus: *how do we share event resources between departments
instead of renting or buying single-use items for every event?* The database tracks the shared pool
of physical items, who asks for them, who gets which unit for which dates, what condition they come
back in, what they cost to repair, and how much money and waste each reuse avoids.

![ER diagram](er_diagram.svg)

---

## 1. Entities

| # | Entity | Type | Purpose |
|---|--------|------|---------|
| 1 | `departments` | strong | Academic departments / student bodies. They host events and contribute units to the pool. |
| 2 | `members` | strong | People: organisers, coordinators (reviewers), storekeepers, admins. |
| 3 | `venues` | strong | Places where events are held. |
| 4 | `events` | strong | A dated event hosted by a department, run by an organiser, at a venue. |
| 5 | `categories` | strong | Groups of resource types (Furniture, Audio & Visual, …). |
| 6 | `resources` | strong | The catalogue: a *type* of item, e.g. "Wireless Microphone", with its replacement value, the cost avoided per reuse and the disposable waste avoided per reuse. |
| 7 | `resource_units` | strong | One physical, asset-tagged item, e.g. `AV-MIC-004`. |
| 8 | `requests` | strong | An organiser's request for resources for an event, with a review workflow. |
| 9 | `request_items` | **weak** (composite PK) | The lines of a request: which resource and how many. |
| 10 | `allocations` | associative | A specific unit assigned to a request line, with its check-out / return lifecycle. |
| 11 | `maintenance` | strong | Repair tickets (auto-opened on damaged return, or manual). |
| 12 | `activity_log` | audit | Append-only history written by triggers. No foreign keys on purpose, so history survives deletes. |

## 2. Relationships (16)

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
| request_item **is fulfilled by** allocation | 1 : N | composite FK `allocations(request_id, resource_id) → request_items` |
| unit **is assigned in** allocation | 1 : N | `allocations.unit_id → resource_units` |
| category **groups** resource | 1 : N | `resources.category_id → categories` |
| resource **is stocked as** unit | 1 : N | `resource_units.resource_id → resources` |
| department **contributes** unit | 1 : N | `resource_units.owner_dept_id → departments` |
| unit **is repaired in** maintenance | 1 : N | `maintenance.unit_id → resource_units` |
| allocation **may open** maintenance | 1 : 0..N | `maintenance.allocation_id → allocations` (ON DELETE SET NULL) |

The **many-to-many** relationship between *requests* and *resources* is resolved by `request_items`,
and the many-to-many between *request lines* and *physical units* is resolved by `allocations`.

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
allocations    (**allocation_id**, *request_id*, *resource_id*, *unit_id*, status DF, allocated_on DF,
                checked_out_on, returned_on, return_condition, return_notes)
                FK (request_id, resource_id) → request_items; UQ(request_id, unit_id);
                CK returned ⇒ returned_on and return_condition present; CK returned_on >= checked_out_on
maintenance    (**maintenance_id**, *unit_id*, *allocation_id*, issue, reported_on DF, status DF,
                repair_cost DF CK, resolved_on)   CK resolved_on >= reported_on; CK closed ⇒ resolved_on
activity_log   (**log_id**, entity_type, entity_id, action, details, logged_at DF)
```

### Constraint summary

| Kind | Count | Examples |
|---|---|---|
| PRIMARY KEY | 12 | one per table; `request_items` has a composite PK |
| FOREIGN KEY | 16 | incl. the composite FK `allocations(request_id, resource_id)` |
| UNIQUE | 10 | `dept_code`, `email`, `sku`, `asset_tag`, `(title, start_date)`, `(request_id, unit_id)` |
| CHECK | 19 | `ck_event_dates`, `ck_item_qty`, `ck_member_email`, `ck_dept_code` (regex), `ck_alloc_returned` |
| NOT NULL | 69 columns | every identifying / required attribute |
| DEFAULT | 22 columns | `status = 'PLANNED'`, `request_date = CURRENT_DATE`, `condition_state = 'GOOD'` |

Referential actions are chosen deliberately: **RESTRICT** protects history (you cannot delete a
department that has events), **CASCADE** removes a request's lines with the request, and
**SET NULL** keeps a maintenance ticket if its allocation is ever removed.

## 4. Functional dependencies and normalization

### Functional dependencies (non-trivial)

```
departments    dept_id → dept_code, dept_name, building;   dept_code → dept_id;   dept_name → dept_id
members        member_id → dept_id, full_name, email, phone, role, is_active;   email → member_id
venues         venue_id → venue_name, building, capacity, is_outdoor;   venue_name → venue_id
events         event_id → title, event_type, dept_id, organizer_id, venue_id, start_date, end_date, …
               (title, start_date) → event_id
categories     category_id → category_name, description
resources      resource_id → category_id, resource_name, sku, unit_value, single_use_cost, waste_per_use_kg
               sku → resource_id;   resource_name → resource_id
resource_units unit_id → resource_id, owner_dept_id, asset_tag, condition_state, acquired_on, …
               asset_tag → unit_id
requests       request_id → event_id, requested_by, request_date, priority, status, reviewed_by, …
request_items  (request_id, resource_id) → qty_requested, purpose
allocations    allocation_id → request_id, resource_id, unit_id, status, timestamps, return_condition
               (request_id, unit_id) → allocation_id;   unit_id → resource_id  (see note below)
maintenance    maintenance_id → unit_id, allocation_id, issue, reported_on, status, repair_cost, resolved_on
```

### Starting point: the un-normalised "event sheet"

Before ReLoop, the store kept one spreadsheet row per event, e.g.

| event | dept | dept building | organiser | organiser phone | venue | items borrowed |
|---|---|---|---|---|---|---|
| HackLoop | CSE, Computer Science & Engg | Block A | Sneha Kulkarni | 98450… | Indoor Sports Complex | "40 chairs (CHR-001…040), 10 tables, 2 projectors" |

Problems: multi-valued cells, repeated department/organiser data, no way to tell which physical chair
went where, and deleting an event loses the only record of a chair's history.

### First Normal Form (1NF) – atomic values, no repeating groups

* The multi-valued "items borrowed" cell is split into **one row per resource line** (`request_items`)
  and **one row per physical unit** (`allocations`).
* Every column holds one atomic value (dates are `DATE`, money is `DECIMAL`, status is an `ENUM`).
* Every table has a primary key, so every row is uniquely identifiable.

### Second Normal Form (2NF) – no partial dependency on part of a composite key

Only tables with a composite key can violate 2NF. In `request_items` with key **(request_id, resource_id)**:

* `qty_requested` and `purpose` depend on **both** parts (how many *of this resource* for *this request*). ✔
* `resource_name`, `sku`, `unit_value` would depend on `resource_id` alone → they are kept in
  `resources`, not repeated in every request line.
* `event_id`, `requested_by`, `status` would depend on `request_id` alone → they are kept in `requests`.

All other tables use a single-column surrogate key, so a partial dependency is impossible. ✔

### Third Normal Form (3NF) – no transitive dependency on the key

| Possible transitive dependency | How the design removes it |
|---|---|
| `event_id → dept_id → dept_name, building` | `events` stores only `dept_id`; names live in `departments`. |
| `event_id → venue_id → capacity` | capacity lives in `venues` only. |
| `unit_id → resource_id → category_id → category_name` | each fact is stored once, in its own table. |
| `request_id → event_id → start_date, end_date` | dates are stored in `events` only; the allocation window is always read through a join. |
| Unit "live status" (available / out / in repair) | **not stored at all**: derived in view `v_unit_status` from allocations and maintenance, so it can never become inconsistent. |
| Totals (reuses, waste avoided, money saved) | derived in views, never stored. |

**Two documented, controlled exceptions** (a viva favourite – know them):

1. `allocations.resource_id` is functionally determined by `unit_id` (a unit belongs to one resource).
   It is kept because it is part of the **composite foreign key** to `request_items`, which guarantees
   that every allocation belongs to a real request line. Trigger `trg_allocations_before_insert` rejects
   any row where it disagrees with the unit's resource, so the redundancy cannot cause an anomaly.
2. `maintenance.unit_id` is derivable from `allocation_id` *when an allocation exists*, but manual
   tickets have no allocation, so the column is required. Trigger `trg_maintenance_before_insert`
   rejects a mismatch.

With these two guarded exceptions every table is in **3NF** (and, apart from them, in BCNF: every
determinant is a candidate key).

## 5. Views (5)

| View | What it provides | SQL features |
|---|---|---|
| `v_unit_status` | Every unit with its **live status**, times used and last use | 3 correlated `EXISTS` sub-queries in a `CASE`, scalar sub-queries |
| `v_resource_inventory` | Stock position, reuses, waste and cost avoided per resource type | view-on-view, `LEFT JOIN`, conditional `SUM` |
| `v_event_overview` | Event + host + venue + organiser + % of demand covered | 4 joins + 2 aggregated derived tables |
| `v_request_fulfilment` | Requested vs allocated per request line, with shortfall | `LEFT JOIN` with filter in `ON`, `GROUP BY` |
| `v_department_impact` | Reuses, savings and damage rate per department | chain of `LEFT JOIN`s, scalar sub-query |

## 6. Triggers (11), function and procedure

| Object | Rule enforced in the database |
|---|---|
| `trg_allocations_before_insert` | unit matches resource; unit not damaged/retired/in repair; request APPROVED; **no double booking** (overlapping dates or unit still checked out) |
| `trg_allocations_after_insert` | audit log |
| `trg_allocations_before_update` | state machine RESERVED → CHECKED_OUT/CANCELLED, CHECKED_OUT → RETURNED; timestamps; return condition required |
| `trg_allocations_after_update` | copy return condition to unit; **auto-open maintenance on DAMAGED**; mark request FULFILLED when all items are back |
| `trg_maintenance_before_insert` | linked allocation's unit must match |
| `trg_maintenance_after_insert` | audit log |
| `trg_maintenance_before_update` | closed tickets cannot reopen; stamp `resolved_on` |
| `trg_maintenance_after_update` | RESOLVED → unit GOOD; WRITTEN_OFF → unit RETIRED |
| `trg_requests_before_update` | request state machine; stamp review date; cannot cancel while units are out |
| `trg_requests_after_update` | cancelling releases reservations; audit log |
| `trg_events_after_update` | cancelling an event cancels its open requests (and, via the previous trigger, releases units) |
| `fn_available_units(resource, start, end)` | number of units free for a date window |
| `sp_auto_allocate(request, OUT n)` | smart allocation: one `INSERT … SELECT` using `ROW_NUMBER() OVER (PARTITION BY resource …)` ranked by **own-department first → least used (wear-levelling) → best condition**; locks candidate rows with `SELECT … FOR UPDATE` |

## 7. Mapping to the university requirements

| Requirement | Minimum | ReLoop |
|---|---|---|
| Entities | 5 | **12** |
| Relationships | 4 | **16** |
| Primary keys | every table | ✔ 12 (one composite) |
| Foreign keys | where relationships exist | ✔ 16 (one composite) |
| Constraints | NOT NULL, UNIQUE, CHECK, DEFAULT | ✔ all four: 69 NOT NULL, 10 UNIQUE, 19 CHECK, 22 DEFAULT |
| Normalization | 3NF | ✔ section 4 |
| INSERT / UPDATE / DELETE / SELECT | all | ✔ through every form in the app; examples D1–D6 in `demo_queries.sql` |
| Joins | 3 types | ✔ INNER, LEFT, RIGHT, SELF, 7-table multi-join (Q1–Q5) |
| Aggregates | COUNT, SUM, AVG, MIN, MAX | ✔ Q6–Q8, reports R2, R7 |
| Nested queries | 2 | ✔ 6 (scalar, IN, NOT EXISTS, correlated, derived table, ALL) – Q9–Q14 |
| Views | 2 | ✔ 5 |
| Reports | 3 | ✔ 8 in the app |
| Extra | – | 11 triggers, 1 stored function, 1 stored procedure, window functions, `WITH ROLLUP`, `UNION ALL`, transactions |
