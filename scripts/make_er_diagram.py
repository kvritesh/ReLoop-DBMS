"""Draw the ReLoop ER diagram (crow's-foot notation) as a standalone SVG.

Output: static/img/er_diagram.svg and docs/er_diagram.svg
    .\\.venv\\Scripts\\python.exe scripts\\make_er_diagram.py
"""
from __future__ import annotations

from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
W, ROW, HEAD = 230, 17, 30

ENTITIES = {
    "departments": ((40, 90), [("dept_id", "PK"), ("dept_code", "UQ"), ("dept_name", "UQ"), ("building", ""),
                              ("created_at", "")]),
    "venues": ((40, 420), [("venue_id", "PK"), ("venue_name", "UQ"), ("building", ""), ("capacity", "CK"),
                          ("is_outdoor", "")]),
    "activity_log": ((40, 640), [("log_id", "PK"), ("entity_type", ""), ("entity_id", ""), ("action", ""),
                                 ("details", ""), ("logged_at", "")]),
    "members": ((330, 70), [("member_id", "PK"), ("dept_id", "FK"), ("full_name", ""), ("email", "UQ"),
                           ("phone", "CK"), ("role", ""), ("is_active", ""), ("created_at", "")]),
    "events": ((330, 340), [("event_id", "PK"), ("title", ""), ("event_type", ""), ("dept_id", "FK"),
                           ("organizer_id", "FK"), ("venue_id", "FK"), ("start_date", ""), ("end_date", "CK"),
                           ("expected_attendance", "CK"), ("status", ""), ("description", ""), ("created_at", "")]),
    "requests": ((620, 70), [("request_id", "PK"), ("event_id", "FK"), ("requested_by", "FK"),
                            ("request_date", ""), ("priority", ""), ("status", ""), ("reviewed_by", "FK"),
                            ("reviewed_on", ""), ("review_note", "")]),
    "request_items": ((620, 350), [("request_id", "PK,FK"), ("resource_id", "PK,FK"), ("qty_requested", "CK"),
                                  ("purpose", "")]),
    "damage_reports": ((620, 560), [("allocation_id", "PK,FK"), ("maintenance_id", "UQ,FK")]),
    "allocations": ((910, 300), [("allocation_id", "PK"), ("request_id", "FK"), ("unit_id", "FK"),
                                ("status", ""), ("allocated_on", ""), ("checked_out_on", ""),
                                ("returned_on", ""), ("return_condition", ""), ("return_notes", "")]),
    "maintenance": ((910, 600), [("maintenance_id", "PK"), ("unit_id", "FK"),
                                ("issue", ""), ("reported_on", ""), ("status", ""), ("repair_cost", "CK"),
                                ("resolved_on", "")]),
    "categories": ((1200, 50), [("category_id", "PK"), ("category_name", "UQ"), ("description", "")]),
    "resources": ((1200, 190), [("resource_id", "PK"), ("category_id", "FK"), ("resource_name", "UQ"),
                               ("sku", "UQ"), ("unit_value", "CK"), ("single_use_cost", "CK"),
                               ("waste_per_use_kg", "CK"), ("description", "")]),
    "resource_units": ((1200, 450), [("unit_id", "PK"), ("resource_id", "FK"), ("owner_dept_id", "FK"),
                                    ("asset_tag", "UQ"), ("condition_state", ""), ("acquired_on", ""),
                                    ("storage_location", ""), ("notes", "")]),
}


def box(name):
    (x, y), attrs = ENTITIES[name]
    return x, y, W, HEAD + ROW * len(attrs) + 8


def anchor(name, attr, side):
    (x, y), attrs = ENTITIES[name]
    idx = [a for a, _ in attrs].index(attr)
    yy = y + HEAD + ROW * idx + ROW / 2 + 3
    return (x if side == "L" else x + W), yy


parts = []


def crow(x, y, direction):
    """Crow's foot ("many") at (x, y); direction = side the line enters from: L or R."""
    d = -1 if direction == "L" else 1
    bx = x + d * 12
    parts.append(f'<path d="M{bx},{y} L{x},{y - 6} M{bx},{y} L{x},{y} M{bx},{y} L{x},{y + 6}" class="rel"/>')
    parts.append(f'<path d="M{bx + d * 4},{y - 6} V{y + 6}" class="rel"/>')  # mandatory bar


def one(x, y, direction):
    d = -1 if direction == "L" else 1
    parts.append(f'<path d="M{x + d * 6},{y - 6} V{y + 6} M{x + d * 10},{y - 6} V{y + 6}" class="rel"/>')


def zero_one(x, y, direction):
    """'zero or one' end: a bar and a small circle."""
    d = -1 if direction == "L" else 1
    parts.append(f'<path d="M{x + d * 6},{y - 6} V{y + 6}" class="rel"/>')
    parts.append(f'<circle cx="{x + d * 14}" cy="{y}" r="4" class="rel ring"/>')


def label(x, y, text):
    w = 7 * len(text) + 8
    parts.append(f'<rect x="{x - w / 2}" y="{y - 10}" width="{w}" height="15" rx="3" class="lbl-bg"/>')
    parts.append(f'<text x="{x}" y="{y + 1}" class="lbl">{escape(text)}</text>')


def edge(src, src_attr, src_side, dst, dst_attr, dst_side, xm, text, lx=None, ly=None):
    x1, y1 = anchor(src, src_attr, src_side)
    x2, y2 = anchor(dst, dst_attr, dst_side)
    parts.append(f'<path d="M{x1},{y1} H{xm} V{y2} H{x2}" class="rel"/>')
    one(x1, y1, "R" if src_side == "R" else "L")
    crow(x2, y2, "L" if dst_side == "L" else "R")
    label(lx if lx is not None else xm, ly if ly is not None else (y1 + y2) / 2, text)


def draw_entity(name):
    x, y, w, h = box(name)
    (_, _), attrs = ENTITIES[name]
    cls = "ent audit" if name == "activity_log" else "ent"
    parts.append(f'<g class="{cls}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" class="box"/>')
    parts.append(f'<path d="M{x},{y + 6} a6,6 0 0 1 6,-6 h{w - 12} a6,6 0 0 1 6,6 v{HEAD - 6} h-{w} z" class="head"/>')
    parts.append(f'<text x="{x + 12}" y="{y + 20}" class="title">{name}</text>')
    for i, (attr, key) in enumerate(attrs):
        ty = y + HEAD + ROW * i + ROW / 2 + 7
        if "PK" in key:
            parts.append(f'<text x="{x + 12}" y="{ty}" class="attr pk">{attr}</text>')
        else:
            parts.append(f'<text x="{x + 12}" y="{ty}" class="attr">{attr}</text>')
        if key:
            parts.append(f'<text x="{x + w - 10}" y="{ty}" class="key">{key}</text>')
    parts.append("</g>")


def main():
    # relationships (1 side -> many side), FK anchored on its own attribute row
    edge("departments", "dept_id", "R", "members", "dept_id", "L", 300, "employs", 290, 112)
    edge("departments", "dept_id", "R", "events", "dept_id", "L", 290, "hosts", 290, 300)
    edge("venues", "venue_id", "R", "events", "venue_id", "L", 305, "held at", 300, 470)
    # members -> events (organises): loop on the left of events
    x1, y1 = anchor("members", "member_id", "L")
    x2, y2 = anchor("events", "organizer_id", "L")
    parts.append(f'<path d="M{x1},{y1} H{x1 - 15} V{y2} H{x2}" class="rel"/>')
    one(x1, y1, "L"); crow(x2, y2, "L")
    edge("members", "member_id", "R", "requests", "requested_by", "L", 590, "submits", 590, 150)
    edge("members", "member_id", "R", "requests", "reviewed_by", "L", 600, "reviews", 598, 205)
    edge("events", "event_id", "R", "requests", "event_id", "L", 580, "needs", 580, 290)
    # requests -> request_items (contains): loop on left
    x1, y1 = anchor("requests", "request_id", "L")
    x2, y2 = anchor("request_items", "request_id", "L")
    parts.append(f'<path d="M{x1},{y1} H{x1 - 12} V{y2} H{x2}" class="rel"/>')
    one(x1, y1, "L"); crow(x2, y2, "L")
    label(x1 - 12, 320, "contains")
    edge("resources", "resource_id", "L", "request_items", "resource_id", "R", 875, "requested as", 1000, 239)
    edge("requests", "request_id", "R", "allocations", "request_id", "L", 893, "receives", 893, 250)
    edge("resource_units", "unit_id", "L", "allocations", "unit_id", "R", 1168, "assigned", 1168, 420)
    edge("resource_units", "unit_id", "L", "maintenance", "unit_id", "R", 1180, "repaired", 1172, 600)
    # optional 1:1 relationship allocation -> maintenance, stored as damage_reports
    for src, src_attr, xm, txt, ly in [("allocations", "allocation_id", 880, "reported in", 520),
                                       ("maintenance", "maintenance_id", 866, "raised by", 640)]:
        x1, y1 = anchor(src, src_attr, "L")
        x2, y2 = anchor("damage_reports", src_attr, "R")
        parts.append(f'<path d="M{x1},{y1} H{xm} V{y2} H{x2}" class="rel"/>')
        one(x1, y1, "L"); zero_one(x2, y2, "R")
        label(xm, ly, txt)
    # categories -> resources and resources -> units: loops on the right
    for (s, sa, d, da, xr, txt, ly) in [("categories", "category_id", "resources", "category_id", 1448, "groups", 150),
                                        ("resources", "resource_id", "resource_units", "resource_id", 1462, "stocked as", 380)]:
        x1, y1 = anchor(s, sa, "R")
        x2, y2 = anchor(d, da, "R")
        parts.append(f'<path d="M{x1},{y1} H{xr} V{y2} H{x2}" class="rel"/>')
        one(x1, y1, "R"); crow(x2, y2, "R")
        label(xr, ly, txt)
    # departments -> resource_units (contributes): route over the top
    bx, by, bw, bh = box("departments")
    x2, y2 = anchor("resource_units", "owner_dept_id", "R")
    sx = bx + 60
    parts.append(f'<path d="M{sx},{by} V28 H1478 V{y2} H{x2}" class="rel rel-long"/>')
    parts.append(f'<path d="M{sx - 6},{by - 6} H{sx + 6} M{sx - 6},{by - 10} H{sx + 6}" class="rel"/>')
    crow(x2, y2, "R")
    label(760, 28, "contributes units to the shared pool")

    for name in ENTITIES:
        draw_entity(name)
    body = "".join(parts)
    note = ("PK primary key · FK foreign key · UQ unique · CK check · || one · crow's foot many · "
            "o| zero or one · activity_log is an audit table filled by triggers (no FKs by design)")
    themes = {
        "er_diagram.svg": dict(bg="#fbfcfb", box="#ffffff", stroke="#2f6f55", head="#1f6f50", title="#ffffff",
                               attr="#23302a", key="#6b7a73", rel="#3d5a4d", lbl="#3d5a4d", lblbg="#f4f7f5",
                               note="#5f6b65", heading="#17201c", audit="#9aa5a0", audithead="#7d8a84"),
        "er_diagram_dark.svg": dict(bg="#0f1311", box="#151a17", stroke="#2c5d48", head="#1b5a40", title="#eafff4",
                                    attr="#d3ddd7", key="#8a978f", rel="#6f9c86", lbl="#9fd1b8", lblbg="#0f1311",
                                    note="#8a978f", heading="#e8eeea", audit="#4b5751", audithead="#36423c"),
    }
    for fname, c in themes.items():
        svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1500 815" width="1500" height="815" font-family="Segoe UI, Arial, sans-serif">
<style>
  .box {{ fill: {c['box']}; stroke: {c['stroke']}; stroke-width: 1.4; }}
  .audit .box {{ stroke: {c['audit']}; stroke-dasharray: 4 3; }}
  .head {{ fill: {c['head']}; }}
  .audit .head {{ fill: {c['audithead']}; }}
  .title {{ fill: {c['title']}; font-size: 13.5px; font-weight: 700; }}
  .attr {{ fill: {c['attr']}; font-size: 12px; }}
  .attr.pk {{ font-weight: 700; text-decoration: underline; }}
  .key {{ fill: {c['key']}; font-size: 10px; font-weight: 700; text-anchor: end; }}
  .rel {{ fill: none; stroke: {c['rel']}; stroke-width: 1.3; }}
  .ring {{ fill: {c['bg']}; }}
  .lbl {{ fill: {c['lbl']}; font-size: 11px; font-style: italic; text-anchor: middle; }}
  .lbl-bg {{ fill: {c['lblbg']}; }}
  .note {{ fill: {c['note']}; font-size: 11.5px; }}
  .heading {{ fill: {c['heading']}; font-size: 16px; font-weight: 700; }}
</style>
<rect width="1500" height="815" fill="{c['bg']}"/>
<text x="40" y="20" class="heading">ReLoop - Entity Relationship Diagram (13 entities, 17 relationships, 3NF)</text>
{body}
<text x="40" y="800" class="note">{note}</text>
</svg>"""
        targets = [ROOT / "static" / "img" / fname]
        if fname == "er_diagram.svg":
            targets.append(ROOT / "docs" / fname)
        for out in targets:
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(svg, encoding="utf-8")
            print("wrote", out.relative_to(ROOT))


if __name__ == "__main__":
    main()
