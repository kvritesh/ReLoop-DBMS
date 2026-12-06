"""Declarative form definitions for master-data entities.

Each entity lists its table, primary key and editable columns. The generic
create/update/delete routes build parameterised INSERT / UPDATE / DELETE
statements ONLY from these whitelisted column names, so user input never
reaches the SQL text itself.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

from .db import query


@dataclass
class Field:
    name: str
    label: str
    kind: str = "text"            # text | email | number | date | select | checkbox | textarea
    required: bool = False
    options: list | None = None   # static [(value, label)]
    options_sql: str | None = None
    attrs: dict = field(default_factory=dict)
    help: str = ""
    decimal: bool = False

    def choices(self):
        if self.options is not None:
            return self.options
        if self.options_sql:
            return [(r["v"], r["l"]) for r in query(self.options_sql)]
        return []


def enum(*values):
    return [(v, v.replace("_", " ").title()) for v in values]


DEPT_OPTIONS = "SELECT dept_id AS v, CONCAT(dept_code, ' - ', dept_name) AS l FROM departments ORDER BY dept_code"

ENTITIES = {
    "departments": dict(
        table="departments", pk="dept_id", label="Department", plural="Departments",
        fields=[
            Field("dept_code", "Code", required=True, attrs={"maxlength": 10}, help="2-10 capital letters, e.g. CSE"),
            Field("dept_name", "Name", required=True, attrs={"maxlength": 100}),
            Field("building", "Building", attrs={"maxlength": 80}),
        ],
        list_sql="""
            SELECT d.dept_id AS id, d.dept_code, d.dept_name, d.building,
                   (SELECT COUNT(*) FROM members m WHERE m.dept_id = d.dept_id)            AS members,
                   (SELECT COUNT(*) FROM events e WHERE e.dept_id = d.dept_id)             AS events,
                   (SELECT COUNT(*) FROM resource_units u WHERE u.owner_dept_id = d.dept_id) AS units_contributed
              FROM departments d ORDER BY d.dept_code""",
        columns=[("dept_code", "Code"), ("dept_name", "Name"), ("building", "Building"),
                 ("members", "Members"), ("events", "Events"), ("units_contributed", "Units contributed")],
    ),
    "members": dict(
        table="members", pk="member_id", label="Member", plural="Members",
        fields=[
            Field("full_name", "Full name", required=True, attrs={"maxlength": 100}),
            Field("dept_id", "Department", "select", required=True, options_sql=DEPT_OPTIONS),
            Field("email", "E-mail", "email", required=True, attrs={"maxlength": 120}),
            Field("phone", "Phone", attrs={"maxlength": 15}, help="Optional. Digits, spaces, + and -"),
            Field("role", "Role", "select", required=True,
                  options=enum("ORGANIZER", "COORDINATOR", "STOREKEEPER", "ADMIN")),
            Field("is_active", "Active", "checkbox"),
        ],
        list_sql="""
            SELECT m.member_id AS id, m.full_name, d.dept_code, m.email, m.phone, m.role,
                   IF(m.is_active, 'Yes', 'No') AS active,
                   (SELECT COUNT(*) FROM events e WHERE e.organizer_id = m.member_id) AS events_organised
              FROM members m JOIN departments d ON d.dept_id = m.dept_id
             ORDER BY d.dept_code, m.full_name""",
        columns=[("full_name", "Name"), ("dept_code", "Dept"), ("email", "E-mail"), ("phone", "Phone"),
                 ("role", "Role"), ("active", "Active"), ("events_organised", "Events organised")],
    ),
    "venues": dict(
        table="venues", pk="venue_id", label="Venue", plural="Venues",
        fields=[
            Field("venue_name", "Venue name", required=True, attrs={"maxlength": 100}),
            Field("building", "Building", required=True, attrs={"maxlength": 80}),
            Field("capacity", "Capacity", "number", required=True, attrs={"min": 1, "max": 20000}),
            Field("is_outdoor", "Outdoor venue", "checkbox"),
        ],
        list_sql="""
            SELECT v.venue_id AS id, v.venue_name, v.building, v.capacity,
                   IF(v.is_outdoor, 'Outdoor', 'Indoor') AS setting,
                   (SELECT COUNT(*) FROM events e WHERE e.venue_id = v.venue_id) AS events_held
              FROM venues v ORDER BY v.venue_name""",
        columns=[("venue_name", "Venue"), ("building", "Building"), ("capacity", "Capacity"),
                 ("setting", "Setting"), ("events_held", "Events")],
    ),
    "categories": dict(
        table="categories", pk="category_id", label="Category", plural="Categories",
        fields=[
            Field("category_name", "Name", required=True, attrs={"maxlength": 60}),
            Field("description", "Description", "textarea", attrs={"maxlength": 255}),
        ],
        list_sql="""
            SELECT c.category_id AS id, c.category_name, c.description,
                   COUNT(r.resource_id) AS resources
              FROM categories c LEFT JOIN resources r ON r.category_id = c.category_id
             GROUP BY c.category_id, c.category_name, c.description
             ORDER BY c.category_name""",
        columns=[("category_name", "Category"), ("description", "Description"), ("resources", "Resource types")],
    ),
    "events": dict(
        table="events", pk="event_id", label="Event", plural="Events", detail="events.detail",
        list_endpoint="events.index",
        fields=[
            Field("title", "Title", required=True, attrs={"maxlength": 150}),
            Field("event_type", "Type", "select", required=True,
                  options=enum("FEST", "WORKSHOP", "SEMINAR", "SPORTS", "CULTURAL", "CONFERENCE", "MEETUP")),
            Field("dept_id", "Host department", "select", required=True, options_sql=DEPT_OPTIONS),
            Field("organizer_id", "Organiser", "select", required=True,
                  options_sql="SELECT m.member_id AS v, CONCAT(m.full_name, ' (', d.dept_code, ')') AS l "
                              "FROM members m JOIN departments d ON d.dept_id = m.dept_id "
                              "WHERE m.is_active ORDER BY m.full_name"),
            Field("venue_id", "Venue", "select", required=True,
                  options_sql="SELECT venue_id AS v, CONCAT(venue_name, ' (cap. ', capacity, ')') AS l "
                              "FROM venues ORDER BY venue_name"),
            Field("start_date", "Start date", "date", required=True),
            Field("end_date", "End date", "date", required=True, help="Must be on/after start (CHECK ck_event_dates)"),
            Field("expected_attendance", "Expected attendance", "number", required=True,
                  attrs={"min": 1, "max": 20000}),
            Field("status", "Status", "select", required=True,
                  options=enum("PLANNED", "ONGOING", "COMPLETED", "CANCELLED")),
            Field("description", "Description", "textarea", attrs={"maxlength": 500}),
        ],
    ),
    "resources": dict(
        table="resources", pk="resource_id", label="Resource type", plural="Resources",
        detail="inventory.resource_detail", list_endpoint="inventory.resources",
        fields=[
            Field("resource_name", "Name", required=True, attrs={"maxlength": 100}),
            Field("sku", "SKU", required=True, attrs={"maxlength": 20}, help="Unique code, e.g. AV-MIC"),
            Field("category_id", "Category", "select", required=True,
                  options_sql="SELECT category_id AS v, category_name AS l FROM categories ORDER BY category_name"),
            Field("unit_value", "Replacement value per unit (₹)", "number", required=True, decimal=True,
                  attrs={"min": 0, "step": "0.01"}),
            Field("single_use_cost", "Cost avoided per reuse (₹)", "number", required=True, decimal=True,
                  attrs={"min": 0, "step": "0.01"}, help="What a department would otherwise spend per event"),
            Field("waste_per_use_kg", "Waste avoided per reuse (kg)", "number", required=True, decimal=True,
                  attrs={"min": 0, "step": "0.001"}, help="Disposable waste (flex, PET, paper) avoided"),
            Field("description", "Description", "textarea", attrs={"maxlength": 255}),
        ],
    ),
    "units": dict(
        table="resource_units", pk="unit_id", label="Physical unit", plural="Units",
        detail="inventory.unit_detail", list_endpoint="inventory.units",
        fields=[
            Field("resource_id", "Resource type", "select", required=True,
                  options_sql="SELECT resource_id AS v, CONCAT(resource_name, ' [', sku, ']') AS l "
                              "FROM resources ORDER BY resource_name"),
            Field("asset_tag", "Asset tag", required=True, attrs={"maxlength": 20}, help="Unique, e.g. AV-MIC-011"),
            Field("owner_dept_id", "Contributed by", "select", required=True, options_sql=DEPT_OPTIONS),
            Field("condition_state", "Condition", "select", required=True,
                  options=enum("NEW", "GOOD", "FAIR", "DAMAGED", "RETIRED")),
            Field("acquired_on", "Acquired on", "date", required=True),
            Field("storage_location", "Storage location", required=True, attrs={"maxlength": 80}),
            Field("notes", "Notes", "textarea", attrs={"maxlength": 255}),
        ],
    ),
}


class FormError(ValueError):
    pass


def parse_form(entity: dict, form) -> dict:
    """Validate submitted values against the field definitions.
    Returns {column: python value}. Raises FormError with a readable message."""
    values, errors = {}, []
    for f in entity["fields"]:
        raw = form.get(f.name, "")
        raw = raw.strip() if isinstance(raw, str) else raw
        if f.kind == "checkbox":
            values[f.name] = 1 if form.get(f.name) in ("1", "on", "true") else 0
            continue
        if raw == "":
            if f.required:
                errors.append(f"{f.label} is required.")
            values[f.name] = None
            continue
        try:
            if f.kind == "number":
                values[f.name] = Decimal(raw) if f.decimal else int(raw)
            elif f.kind == "date":
                values[f.name] = dt.date.fromisoformat(raw)
            elif f.kind == "select":
                allowed = {str(v) for v, _ in f.choices()}
                if raw not in allowed:
                    raise ValueError
                values[f.name] = raw
            else:
                maxlength = f.attrs.get("maxlength")
                if maxlength and len(raw) > maxlength:
                    errors.append(f"{f.label} must be at most {maxlength} characters.")
                values[f.name] = raw
        except (ValueError, InvalidOperation):
            errors.append(f"{f.label}: '{raw}' is not a valid value.")
    if errors:
        raise FormError(" ".join(errors))
    return values


def insert_sql(entity: dict, values: dict):
    cols = list(values)
    sql = (f"INSERT INTO {entity['table']} ({', '.join(cols)}) "
           f"VALUES ({', '.join(['%s'] * len(cols))})")
    return sql, [values[c] for c in cols]


def update_sql(entity: dict, values: dict, pk_value):
    cols = list(values)
    sql = (f"UPDATE {entity['table']} SET {', '.join(f'{c} = %s' for c in cols)} "
           f"WHERE {entity['pk']} = %s")
    return sql, [values[c] for c in cols] + [pk_value]
