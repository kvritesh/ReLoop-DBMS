"""Create (or re-create) the ReLoop database and load schema, data, views,
triggers and stored routines.

Usage (PowerShell, from the project root):
    .\\.venv\\Scripts\\python.exe scripts\\setup_db.py            # uses DB_NAME from .env
    .\\.venv\\Scripts\\python.exe scripts\\setup_db.py --db reloop_test

The script only ever drops the single database it is asked to build.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SQL_FILES = ["01_schema.sql", "02_seed.sql", "03_views.sql", "04_triggers.sql", "05_procedures.sql"]
SAFE_NAME = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def split_statements(script: str) -> list[str]:
    """Split a MySQL script into statements, honouring DELIMITER changes,
    quoted strings and comments (like the mysql command-line client)."""
    statements, buf = [], []
    delimiter = ";"
    i, n = 0, len(script)
    in_str = None
    while i < n:
        # DELIMITER directive at the start of a line
        if in_str is None and (i == 0 or script[i - 1] == "\n"):
            m = re.match(r"[ \t]*DELIMITER[ \t]+(\S+)[ \t]*(\r?\n|$)", script[i:], re.IGNORECASE)
            if m:
                delimiter = m.group(1)
                i += m.end()
                continue
        ch = script[i]
        if in_str:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(script[i + 1])
                i += 2
                continue
            if ch == in_str:
                if i + 1 < n and script[i + 1] == in_str:  # doubled quote
                    buf.append(script[i + 1])
                    i += 2
                    continue
                in_str = None
            i += 1
            continue
        if ch in ("'", '"', "`"):
            in_str = ch
            buf.append(ch)
            i += 1
            continue
        if script.startswith("--", i) and (i + 2 >= n or script[i + 2] in " \t\r\n"):
            j = script.find("\n", i)
            i = n if j == -1 else j + 1
            buf.append("\n")
            continue
        if script.startswith("/*", i):
            j = script.find("*/", i + 2)
            i = n if j == -1 else j + 2
            continue
        if script.startswith(delimiter, i):
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
            i += len(delimiter)
            continue
        buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def connection_settings() -> dict:
    load_dotenv(ROOT / ".env")
    return {
        "host": os.getenv("DB_HOST", "127.0.0.1"),
        "port": int(os.getenv("DB_PORT", "3306")),
        "user": os.getenv("DB_USER", "root"),
        "password": os.getenv("DB_PASSWORD", ""),
        "charset": "utf8mb4",
    }


def build_database(db_name: str, quiet: bool = False) -> dict:
    if not SAFE_NAME.match(db_name):
        raise ValueError(f"Unsafe database name: {db_name!r}")
    conn = pymysql.connect(**connection_settings(), autocommit=True)
    counts = {}
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS `{db_name}`")
            cur.execute(f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci")
            cur.execute(f"USE `{db_name}`")
            for name in SQL_FILES:
                script = (ROOT / "database" / name).read_text(encoding="utf-8")
                stmts = split_statements(script)
                for stmt in stmts:
                    cur.execute(stmt)
                if not quiet:
                    print(f"  ran {name:<20} ({len(stmts)} statements)")
            cur.execute(
                "SELECT table_name, table_rows FROM information_schema.tables "
                "WHERE table_schema = %s AND table_type = 'BASE TABLE' ORDER BY table_name", (db_name,))
            for (table, _) in cur.fetchall():
                cur.execute(f"SELECT COUNT(*) FROM `{table}`")
                counts[table] = cur.fetchone()[0]
    finally:
        conn.close()
    return counts


def main() -> int:
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser(description="Build the ReLoop MySQL database")
    parser.add_argument("--db", default=os.getenv("DB_NAME", "reloop"), help="database name to (re)create")
    args = parser.parse_args()
    print(f"Building database '{args.db}' on {connection_settings()['host']} ...")
    try:
        counts = build_database(args.db)
    except pymysql.MySQLError as exc:
        print(f"MySQL error: {exc}")
        return 1
    print("Row counts:")
    for table, n in counts.items():
        print(f"  {table:<16} {n:>6}")
    print("Done. Start the app with:  .\\.venv\\Scripts\\python.exe app.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
