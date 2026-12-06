"""ReLoop - Event Resource Circulation System (Flask application factory)."""
from __future__ import annotations

import datetime as dt
import mimetypes
import os
import secrets
from decimal import Decimal
from pathlib import Path

import pymysql
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

from . import db

ROOT = Path(__file__).resolve().parent.parent


def create_app(overrides: dict | None = None) -> Flask:
    load_dotenv(ROOT / ".env")
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.config.update(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        DB_HOST=os.getenv("DB_HOST", "127.0.0.1"),
        DB_PORT=int(os.getenv("DB_PORT", "3306")),
        DB_USER=os.getenv("DB_USER", "root"),
        DB_PASSWORD=os.getenv("DB_PASSWORD", ""),
        DB_NAME=os.getenv("DB_NAME", "reloop"),
        CSRF_ENABLED=True,
    )
    if overrides:
        app.config.update(overrides)

    app.teardown_appcontext(db.close_db)

    from .routes import circulation, dashboard, directory, events, inventory, reports, requests_bp, sqllab
    for bp in (dashboard.bp, events.bp, inventory.bp, requests_bp.bp, circulation.bp, directory.bp,
               reports.bp, sqllab.bp):
        app.register_blueprint(bp)

    mimetypes.add_type("application/manifest+json", ".webmanifest")

    @app.route("/favicon.ico")
    def favicon():
        return app.send_static_file("img/brand/favicon.ico")

    _register_security(app)
    _register_filters(app)
    _register_errors(app)
    return app


# --------------------------------------------------------------------------
def _register_security(app: Flask) -> None:
    def csrf_token() -> str:
        if "_csrf" not in session:
            session["_csrf"] = secrets.token_hex(16)
        return session["_csrf"]

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and app.config.get("CSRF_ENABLED", True):
            sent = request.form.get("_csrf", "")
            if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
                abort(400, description="The form expired. Please reload the page and try again.")

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp


def indian_grouping(n: int) -> str:
    s = str(abs(int(n)))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if n < 0 else "") + s


def _register_filters(app: Flask) -> None:
    @app.template_filter("inr")
    def inr(value):
        if value is None:
            return "-"
        return "₹" + indian_grouping(round(float(value)))

    @app.template_filter("num")
    def num(value, places=0):
        if value is None:
            return "-"
        if places:
            return f"{float(value):,.{places}f}"
        return indian_grouping(round(float(value)))

    @app.template_filter("d")
    def fmt_date(value):
        if not value:
            return "-"
        if isinstance(value, str):
            return value
        return value.strftime("%d %b %Y")

    @app.template_filter("dt")
    def fmt_datetime(value):
        if not value:
            return "-"
        return value.strftime("%d %b %Y, %H:%M")

    @app.template_filter("label")
    def label(value):
        return str(value or "").replace("_", " ").title()

    @app.template_filter("cell")
    def cell(value):
        """Generic formatting for report / SQL-lab cells."""
        if value is None:
            return "NULL"
        if isinstance(value, dt.datetime):
            return value.strftime("%Y-%m-%d %H:%M")
        if isinstance(value, dt.date):
            return value.isoformat()
        if isinstance(value, Decimal):
            return f"{value:,.2f}" if value != value.to_integral() else f"{int(value):,}"
        if isinstance(value, int):
            return f"{value:,}"
        return value

    STATUS_TONES = {
        "AVAILABLE": "green", "RETURNED": "green", "FULFILLED": "green", "COMPLETED": "green",
        "RESOLVED": "green", "APPROVED": "blue", "RESERVED": "blue", "PLANNED": "blue", "NEW": "green",
        "GOOD": "green", "ONGOING": "amber", "CHECKED_OUT": "amber", "IN_PROGRESS": "amber",
        "PENDING": "amber", "FAIR": "amber", "OPEN": "red", "DAMAGED": "red", "IN_MAINTENANCE": "red",
        "REJECTED": "red", "OVERDUE": "red", "HIGH": "red", "CANCELLED": "gray", "RETIRED": "gray",
        "WRITTEN_OFF": "gray", "LOW": "gray", "NORMAL": "blue",
    }

    @app.template_filter("tone")
    def tone(value):
        return STATUS_TONES.get(str(value), "gray")

    @app.context_processor
    def inject_globals():
        return {"today": dt.date.today(), "endpoint": request.endpoint or ""}


def _register_errors(app: Flask) -> None:
    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/error.html", code=404, title="Page not found",
                               message="The record or page you asked for does not exist."), 404

    @app.errorhandler(400)
    def bad_request(e):
        return render_template("errors/error.html", code=400, title="Bad request",
                               message=getattr(e, "description", "Bad request")), 400

    @app.errorhandler(pymysql.MySQLError)
    def db_error(e):
        code = e.args[0] if e.args else None
        if code in (2003, 1045, 1049, 2013):
            return render_template("errors/error.html", code=503, title="Database unavailable",
                                   message=db.friendly_error(e) + " Check that MySQL is running and that "
                                   ".env has the right credentials, then run scripts/setup_db.py."), 503
        flash(db.friendly_error(e), "error")
        return redirect(request.referrer or url_for("dashboard.index"))
