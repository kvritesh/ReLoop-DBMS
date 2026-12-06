"""Generic CRUD for master data (departments, members, venues, categories) and
the shared create / edit / delete handlers used by events, resources and units."""
from __future__ import annotations

import pymysql
from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from .. import db
from ..crud import ENTITIES, FormError, insert_sql, parse_form, update_sql

bp = Blueprint("directory", __name__)
DIRECTORY_TABS = ["departments", "members", "venues", "categories"]


def _entity(name: str) -> dict:
    if name not in ENTITIES:
        abort(404)
    return ENTITIES[name]


def _after_save(name: str, entity: dict, pk):
    if entity.get("detail"):
        return redirect(url_for(entity["detail"], **{"item_id": pk}))
    return redirect(url_for("directory.listing", name=name))


@bp.route("/directory/")
def index():
    return redirect(url_for("directory.listing", name="departments"))


@bp.route("/directory/<name>")
def listing(name):
    if name not in DIRECTORY_TABS:
        abort(404)
    entity = _entity(name)
    rows = db.query(entity["list_sql"])
    return render_template("directory/list.html", name=name, entity=entity, rows=rows, tabs=DIRECTORY_TABS,
                           sql=entity["list_sql"])


@bp.route("/manage/<name>/new", methods=["GET", "POST"])
def create(name):
    entity = _entity(name)
    values = {k: v for k, v in request.args.items()}
    if request.method == "POST":
        values = request.form.to_dict()
        try:
            data = parse_form(entity, request.form)
            sql, args = insert_sql(entity, data)
            new_id = db.execute(sql, args)
            db.commit()
            flash(f"{entity['label']} created.", "success")
            return _after_save(name, entity, new_id)
        except FormError as e:
            flash(str(e), "error")
        except pymysql.MySQLError as e:
            db.rollback()
            flash(db.friendly_error(e), "error")
    defaults = {"is_active": 1, "status": "PLANNED", "condition_state": "NEW", "storage_location": "Central Store",
                "expected_attendance": 100, "unit_value": "0", "single_use_cost": "0", "waste_per_use_kg": "0"}
    for k, v in defaults.items():
        values.setdefault(k, v)
    return render_template("directory/form.html", name=name, entity=entity, values=values, item_id=None)


@bp.route("/manage/<name>/<int:item_id>/edit", methods=["GET", "POST"])
def edit(name, item_id):
    entity = _entity(name)
    row = db.query(f"SELECT * FROM {entity['table']} WHERE {entity['pk']} = %s", (item_id,), one=True)
    if not row:
        abort(404)
    values = {k: ("" if v is None else v) for k, v in row.items()}
    if request.method == "POST":
        values = request.form.to_dict()
        try:
            data = parse_form(entity, request.form)
            sql, args = update_sql(entity, data, item_id)
            db.execute(sql, args)
            db.commit()
            flash(f"{entity['label']} updated.", "success")
            return _after_save(name, entity, item_id)
        except FormError as e:
            flash(str(e), "error")
        except pymysql.MySQLError as e:
            db.rollback()
            flash(db.friendly_error(e), "error")
    return render_template("directory/form.html", name=name, entity=entity, values=values, item_id=item_id)


@bp.route("/manage/<name>/<int:item_id>/delete", methods=["POST"])
def delete(name, item_id):
    entity = _entity(name)
    try:
        affected = db.execute(f"DELETE FROM {entity['table']} WHERE {entity['pk']} = %s", (item_id,))
        db.commit()
        if affected:
            flash(f"{entity['label']} deleted.", "success")
        else:
            flash(f"{entity['label']} not found.", "error")
    except pymysql.MySQLError as e:
        db.rollback()
        flash(db.friendly_error(e), "error")
        return redirect(request.referrer or url_for("dashboard.index"))
    if entity.get("list_endpoint"):
        return redirect(url_for(entity["list_endpoint"]))
    return redirect(url_for("directory.listing", name=name))
