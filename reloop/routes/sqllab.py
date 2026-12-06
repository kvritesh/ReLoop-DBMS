"""SQL Lab: run the documented demonstration queries (database/demo_queries.sql)
and ad-hoc read-only SELECTs - handy for answering examiner questions live."""
from __future__ import annotations

import re
from pathlib import Path

import pymysql
from flask import Blueprint, render_template, request

from .. import db

bp = Blueprint("sqllab", __name__, url_prefix="/sql-lab")
DEMO_FILE = Path(__file__).resolve().parents[2] / "database" / "demo_queries.sql"
READ_ONLY_START = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE|DESC|EXPLAIN)\b", re.IGNORECASE)


def load_demo_queries() -> list[dict]:
    """Parse blocks that start with '-- @q <Group> | <Title>'; following '-- ' lines
    are the explanation and the SQL runs until the terminating semicolon."""
    items, cur = [], None
    for line in DEMO_FILE.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^--\s*@q\s+(.+?)\s*\|\s*(.+)$", line)
        if m:
            if cur:
                items.append(cur)
            cur = {"group": m.group(1).strip(), "title": m.group(2).strip(), "notes": [], "sql": []}
            continue
        if cur is None:
            continue
        if line.startswith("--") and not cur["sql"]:
            cur["notes"].append(line.lstrip("- ").rstrip())
            continue
        if line.strip() or cur["sql"]:
            cur["sql"].append(line)
        if line.rstrip().endswith(";") and cur["sql"]:
            items.append(cur)
            cur = None
    if cur:
        items.append(cur)
    for i, it in enumerate(items, start=1):
        it["id"] = i
        it["sql"] = "\n".join(it["sql"]).strip().rstrip(";")
        it["notes"] = " ".join(n for n in it["notes"] if n)
        it["runnable"] = bool(READ_ONLY_START.match(it["sql"]))
    return items


@bp.route("/", methods=["GET", "POST"])
def index():
    queries = load_demo_queries()
    selected, sql, result, error = None, "", None, None
    qid = request.args.get("q", type=int)
    if request.method == "POST":
        sql = (request.form.get("sql") or "").strip().rstrip(";")
    elif qid:
        selected = next((q for q in queries if q["id"] == qid), None)
        if selected:
            sql = selected["sql"]
    if sql:
        if not READ_ONLY_START.match(sql) or ";" in sql:
            if selected and not selected["runnable"]:
                error = ("This is a data-changing (DML) example. The app performs these operations through its "
                         "forms; to run it by hand use MySQL Workbench inside START TRANSACTION ... ROLLBACK.")
            else:
                error = "The SQL Lab only runs a single read-only statement (SELECT / WITH / SHOW / DESCRIBE / EXPLAIN)."
        else:
            try:
                columns, rows, truncated = db.run_readonly(sql)
                result = {"columns": columns, "rows": rows, "truncated": truncated}
            except pymysql.MySQLError as e:
                error = db.friendly_error(e)
    groups: dict = {}
    for q in queries:
        groups.setdefault(q["group"], []).append(q)
    return render_template("sqllab.html", groups=groups, selected=selected, sql=sql, result=result, error=error,
                           total=len(queries))
