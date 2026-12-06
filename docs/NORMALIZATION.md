# ReLoop – Normalization Analysis (1NF → 2NF → 3NF → BCNF)

This document checks every table in the ReLoop schema against the normal forms using
**functional dependencies (FDs)**, not intuition. It also records the audit that changed the
schema: two attributes in the earlier design were genuinely redundant, so they were **removed**
rather than defended.

**Result:** all 13 relations are in **3NF**, and in fact in **Boyce–Codd Normal Form (BCNF)**.
In every relation, every non-trivial FD has a candidate key on its left-hand side.

---

## 1. Definitions used

| Term | Meaning |
|---|---|
| **Functional dependency** X → Y | Any two rows that agree on X must agree on Y. |
| **Candidate key** | A minimal set of attributes that determines every attribute. |
| **Prime attribute** | An attribute that is part of some candidate key. |
| **1NF** | Every attribute holds one atomic value; there are no repeating groups; every row is identifiable by a key. |
| **2NF** | 1NF, and no non-prime attribute depends on only **part** of a composite candidate key (no partial dependency). |
| **3NF** | 2NF, and no non-prime attribute depends on the key **through** another non-prime attribute (no transitive dependency). Formally: for every non-trivial FD X → A, X is a superkey **or** A is prime. |
| **BCNF** | For every non-trivial FD X → A, X is a superkey. |

A dependency counts only if it is a **rule of the business**, true for every possible row, not
merely true of today's data. Where the sample data happened to suggest a false dependency, the
data was corrected with counterexample rows (§4).

---

## 2. What the audit found and what changed

### 2.1 Violation 1 – `allocations.resource_id` (transitive dependency)

The earlier `allocations` table was:

```
allocations(allocation_id, request_id, resource_id, unit_id, status, allocated_on, ...)
```

A physical unit belongs to exactly one resource type, so **`unit_id → resource_id`**. That gives:

```
allocation_id → unit_id → resource_id
```

`unit_id` is not a superkey of `allocations` (one unit is allocated many times over its life), and
`resource_id` is not prime. **This is a transitive dependency, a genuine 3NF violation.**
The anomalies are real:

* **Update anomaly:** correcting a unit's resource type would require updating every past allocation row, or the copies would disagree.
* **Insertion anomaly:** an allocation could be inserted with a `resource_id` that contradicts its unit.

**Fix:** `resource_id` was **removed** from `allocations`. The resource type of an allocated unit
is read through `resource_units`, where it is stored once. The old composite foreign key to
`request_items(request_id, resource_id)` was replaced by a plain foreign key
`allocations.request_id → requests`.

### 2.2 Violation 2 – `maintenance.allocation_id` (transitive dependency through a nullable FK)

The earlier `maintenance` table was:

```
maintenance(maintenance_id, unit_id, allocation_id NULL, issue, reported_on, status, repair_cost, resolved_on)
```

For tickets raised by a damaged return, `allocation_id` is set, and an allocation determines its unit:

```
maintenance_id → allocation_id → unit_id
```

So `unit_id` was stored twice for those tickets: once directly, and once derivable through the
allocation. This is a transitive dependency for those rows, and the nullable column made the
relation awkward to reason about.

**Fix:** the link was moved into its own relation:

```
damage_reports(allocation_id PK, maintenance_id UNIQUE)
maintenance(maintenance_id PK, unit_id, issue, reported_on, status, repair_cost, resolved_on)
```

`maintenance` no longer contains `allocation_id`, so the chain is gone and every ticket keeps its
unit, which manual tickets need. `damage_reports` models the **optional one-to-one** relationship
"this damaged return raised this ticket" with no NULLs. Both of its columns are candidate keys.

### 2.3 What was *not* changed, and why

Normalization should not add complexity for its own sake. These were examined and kept:

| Candidate concern | Verdict |
|---|---|
| `events.status` vs dates | Not an FD: `CANCELLED` cannot be derived from dates, and an event may be marked completed late. `status` is a lifecycle fact set by people. |
| `allocations.status` vs its timestamps | Not an FD: (`checked_out_on` NULL, `returned_on` NULL) fits both `RESERVED` and `CANCELLED`. CHECK constraints keep them consistent. |
| `maintenance.status` vs `resolved_on` | Not an FD in either direction (OPEN and IN_PROGRESS both have NULL). |
| `resource_units.condition_state` | The unit's **current** assessed condition. It is changed by returns, repairs, write-offs and manual reassessment, so it is not determined by any other attribute set. The history lives in `allocations.return_condition` and `maintenance`. |
| `resources.sku`, `resource_units.asset_tag` prefixes | These are **opaque identifiers** (candidate keys). Their mnemonic prefixes are not used by any query, and a candidate key may determine other attributes in BCNF. |
| Derived totals (reuses, waste, savings) and unit live status | **Not stored at all.** They are computed in views (`v_unit_status`, `v_resource_inventory`, …), so they cannot go stale. |
| `activity_log.details` text | An audit **snapshot**, deliberately frozen at the time of the event and never queried as data (§3.13). |

### 2.4 Rules that remain as triggers, and why that is not a normalization issue

Normal forms constrain dependencies **inside** one relation. Some genuine business rules span
several relations. No normal form can express them, and they exist in any correct design:

* an allocated unit must be of a resource type the request asked for, and a request cannot receive more units than it asked for;
* a damage report must link a return inspected as DAMAGED to a ticket for **that** unit;
* request lines cannot change after review, allocations cannot be moved, and a unit with history cannot change type.

These are enforced by triggers. **No trigger keeps two copies of the same fact in sync.** That
was the role the removed columns forced triggers into, and it no longer exists.

---

## 3. Table-by-table verification

Notation: **bold** = primary key; CK = candidate key; FDs list only non-trivial dependencies.

### 3.1 `departments`

`departments(`**dept_id**`, dept_code, dept_name, building, created_at)`

* **CKs:** {dept_id}, {dept_code}, {dept_name}. All three are unique (PK + 2 UNIQUE).
* **FDs:** dept_id → dept_code, dept_name, building, created_at · dept_code → dept_id · dept_name → dept_id
* **1NF** ✔ atomic values. **2NF** ✔ single-attribute keys. **3NF/BCNF** ✔ every determinant is a candidate key. `building` describes the department, not another attribute.

### 3.2 `members`

`members(`**member_id**`, dept_id, full_name, email, phone, role, is_active, created_at)`

* **CKs:** {member_id}, {email}
* **FDs:** member_id → all · email → member_id
* `dept_id → (anything else in members)`? No: department attributes live in `departments`.
* **BCNF** ✔. Anomaly check: a department's name lives only in `departments`, so renaming it touches one row.

### 3.3 `venues`

`venues(`**venue_id**`, venue_name, building, capacity, is_outdoor)`

* **CKs:** {venue_id}, {venue_name}
* **FDs:** venue_id → all · venue_name → venue_id
* **BCNF** ✔. Capacity is stored once, here, never copied into events.

### 3.4 `events`

`events(`**event_id**`, title, event_type, dept_id, organizer_id, venue_id, start_date, end_date, expected_attendance, status, description, created_at)`

* **CKs:** {event_id}, {title, start_date} (UNIQUE)
* **FDs:** event_id → all · (title, start_date) → event_id
* **Suspected transitive dependency checked:** event_id → organizer_id → dept_id? That would hold
  only if the host department always had to be the organiser's own department. It is not a rule:
  a student from one department may organise another body's event. The data contains
  counterexamples. *Blood Donation Drive* is hosted by **SAC** but organised by **Vikram Singh (CE)**,
  and *Republic Day Celebration* (SAC) is organised by **Siddharth Rao (CULT)**. So `organizer_id ↛ dept_id`.
  The test `test_functional_dependencies_hold_in_data` asserts this.
* `venue_id → capacity` is **not** stored in events. Duration is derived, not stored.
* **BCNF** ✔

### 3.5 `categories`

`categories(`**category_id**`, category_name, description)` – CKs {category_id}, {category_name}. **BCNF** ✔

### 3.6 `resources`

`resources(`**resource_id**`, category_id, resource_name, sku, unit_value, single_use_cost, waste_per_use_kg, description)`

* **CKs:** {resource_id}, {resource_name}, {sku}
* **FDs:** resource_id → all · sku → resource_id · resource_name → resource_id
* `category_id → category_name` would be transitive, so `category_name` lives only in `categories`. ✔
* **BCNF** ✔

### 3.7 `resource_units`

`resource_units(`**unit_id**`, resource_id, owner_dept_id, asset_tag, condition_state, acquired_on, storage_location, notes)`

* **CKs:** {unit_id}, {asset_tag}
* **FDs:** unit_id → all · asset_tag → unit_id
* **Suspected transitive dependency checked:** unit_id → owner_dept_id → storage_location? In the
  first sample data every unit owned by, say, CSE was in the "CSE Store Room", which made the FD
  *look* real. It is not a rule: pooled units are often kept in the Central Store regardless of owner.
  41 units now demonstrate this (all 8 owners have units in more than one location), so `owner_dept_id ↛ storage_location`.
* `resource_id → category_id, unit_value …` stays in `resources`, never copied here.
* **BCNF** ✔

### 3.8 `requests`

`requests(`**request_id**`, event_id, requested_by, request_date, priority, status, reviewed_by, reviewed_on, review_note)`

* **CK:** {request_id}
* **FDs:** request_id → all
* `event_id → start_date, end_date` would be transitive, so the dates are **not** stored here. The allocation window is always read from `events`.
* `requested_by` is not necessarily the organiser: a coordinator may request on an organiser's behalf. Request 15 (Blood Donation Drive) is requested by its organiser Vikram Singh, who is not from the host department.
* **BCNF** ✔

### 3.9 `request_items` (composite key – the 2NF showcase)

`request_items(`**request_id, resource_id**`, qty_requested, purpose)`

* **CK:** {request_id, resource_id}
* **FDs:** (request_id, resource_id) → qty_requested, purpose
* **2NF check:** does any non-prime attribute depend on **part** of the key?
  * `qty_requested`: how many *of this resource* for *this request*. It needs both parts. ✔
  * `purpose`: why *this resource* is needed for *this request*. It needs both parts. ✔
  * Attributes that would depend on `resource_id` alone (`resource_name`, `sku`, `unit_value`) are in `resources`; those that would depend on `request_id` alone (`event_id`, `status`) are in `requests`.
* **3NF/BCNF** ✔ The only determinant is the key.

### 3.10 `allocations` (normalized)

`allocations(`**allocation_id**`, request_id, unit_id, status, allocated_on, checked_out_on, returned_on, return_condition, return_notes)`

* **CKs:** {allocation_id}, {request_id, unit_id} (UNIQUE: a unit is allocated to a request at most once)
* **FDs:** allocation_id → all · (request_id, unit_id) → allocation_id
* `unit_id → resource_id` is no longer a problem: `resource_id` is **not in this table** (§2.1).
* `request_id → event_id → dates` is not stored here.
* **BCNF** ✔

### 3.11 `maintenance` (normalized)

`maintenance(`**maintenance_id**`, unit_id, issue, reported_on, status, repair_cost, resolved_on)`

* **CK:** {maintenance_id}
* **FDs:** maintenance_id → all
* The former chain maintenance_id → allocation_id → unit_id is gone (§2.2).
* **BCNF** ✔

### 3.12 `damage_reports` (new)

`damage_reports(`**allocation_id**`, maintenance_id)`

* **CKs:** {allocation_id} (PK), {maintenance_id} (UNIQUE). One damaged return raises at most one ticket, and one ticket comes from at most one return.
* **FDs:** allocation_id → maintenance_id · maintenance_id → allocation_id. Both determinants are candidate keys.
* No NULLs: a ticket without a damaged return simply has no row here.
* **BCNF** ✔

### 3.13 `activity_log` (audit trail)

`activity_log(`**log_id**`, entity_type, entity_id, action, details, logged_at)`

* **CK:** {log_id}
* **FDs:** log_id → all. `(entity_type, entity_id)` identifies the subject but determines nothing; many log rows share it.
* `details` is a human-readable **snapshot**. For example it records the asset tag *as it was at that moment*. Freezing history is the purpose of an audit table, and no query reads values out of this text. There are deliberately no foreign keys, so history survives deletions.
* **BCNF** ✔

---

## 4. Evidence in the database

| Check | Where | Result |
|---|---|---|
| Removed columns stay removed | `tests/test_database.py::test_redundant_columns_are_gone` | `allocations.resource_id` and `maintenance.allocation_id` do not exist |
| Every candidate key is unique in the data | `test_functional_dependencies_hold_in_data` | 0 duplicates on any declared CK |
| Suspected FDs are false | same test | ≥1 event whose host ≠ organiser's department; ≥1 owner with units in several locations |
| `damage_reports` has two candidate keys | `test_damage_reports_keys` | PRIMARY + `uq_damage_maintenance` |
| Migration was lossless | `scripts/migrate_3nf.py` | every dropped `resource_id` equalled its unit's resource; all 22 ticket links moved |
| Migrated DB = fresh build | `scripts/compare_schemas.py reloop reloop_test` | identical structure (86 columns, 60 constraints, 49 index entries, 16 triggers) and identical data in all 13 tables |

---

## 5. Viva quick answers

* **"Is your schema in 3NF?"** Yes, and in BCNF. In every table, every non-trivial functional dependency has a candidate key on its left-hand side.
* **"There used to be `allocations.resource_id`. Why remove it?"** Because `unit_id → resource_id`, so `allocation_id → unit_id → resource_id` was a transitive dependency. It allowed contradictory rows and forced repeated updates. The resource is now read through the unit.
* **"Then how do you know an allocation matches what was requested?"** That is a cross-table business rule (the unit's type must be one of the request's lines, and the quantity must not be exceeded). No normal form can express it, so a trigger enforces it.
* **"Why a separate `damage_reports` table?"** It records an optional one-to-one relationship without a nullable foreign key, and it removes the chain `maintenance_id → allocation_id → unit_id`.
* **"Show me 2NF."** `request_items(request_id, resource_id, qty_requested, purpose)`: both non-key attributes need the whole composite key.
* **"Show me a dependency that looks real but isn't."** Host department vs organiser's department, and owner vs storage location. Each has counterexample rows, so neither is an FD.
