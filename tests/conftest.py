"""Test fixtures. Tests run against a REAL MySQL database (TEST_DB_NAME, default
reloop_test) that is rebuilt from the SQL files at the start of the session, so
constraints, views, triggers and procedures are exercised exactly as in production.
The development database (DB_NAME) is never touched."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pymysql
import pytest
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")

from reloop import create_app  # noqa: E402
from scripts.setup_db import build_database  # noqa: E402

TEST_DB = os.getenv("TEST_DB_NAME", "reloop_test")
CSRF = "test-token"


@pytest.fixture(scope="session")
def test_db():
    if TEST_DB == os.getenv("DB_NAME", "reloop"):
        pytest.exit("TEST_DB_NAME must differ from DB_NAME", returncode=2)
    try:
        counts = build_database(TEST_DB, quiet=True)
    except pymysql.MySQLError as exc:
        pytest.skip(f"MySQL not available for tests: {exc}")
    return counts


@pytest.fixture(scope="module")
def app(test_db):
    """Fresh schema + seed per test module so modules cannot affect each other."""
    build_database(TEST_DB, quiet=True)
    application = create_app({"DB_NAME": TEST_DB, "TESTING": True})
    return application


@pytest.fixture()
def client(app):
    c = app.test_client()
    with c.session_transaction() as s:
        s["_csrf"] = CSRF
    return c


@pytest.fixture()
def conn(test_db):
    c = pymysql.connect(host=os.getenv("DB_HOST", "127.0.0.1"), port=int(os.getenv("DB_PORT", "3306")),
                        user=os.getenv("DB_USER", "root"), password=os.getenv("DB_PASSWORD", ""),
                        database=TEST_DB, cursorclass=pymysql.cursors.DictCursor, autocommit=False)
    yield c
    c.rollback()
    c.close()


def post(client, url, data=None, follow=True):
    payload = {"_csrf": CSRF}
    payload.update(data or {})
    return client.post(url, data=payload, follow_redirects=follow)
