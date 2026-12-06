"""Migrate an existing ReLoop database (original schema) to the strict-3NF schema
in place, preserving all data.

    .\\.venv\\Scripts\\python.exe scripts\\migrate_3nf.py            # DB_NAME from .env
    .\\.venv\\Scripts\\python.exe scripts\\migrate_3nf.py --db other

Safe to re-run: it does nothing if the database is already migrated.
Take a backup first (mysqldump); MySQL DDL cannot be rolled back.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.setup_db import SAFE_NAME, connection_settings, split_statements  # noqa: E402

LOSSLESS_CHECKS = {
    "allocations.resource_id differs from its unit's resource":
        "SELECT COUNT(*) FROM allocations a JOIN resource_units u ON u.unit_id = a.unit_id "
        "WHERE a.resource_id <> u.resource_id",
    "maintenance.unit_id differs from its allocation's unit":
        "SELECT COUNT(*) FROM maintenance m JOIN allocations a ON a.allocation_id = m.allocation_id "
        "WHERE m.unit_id <> a.unit_id",
    "an allocation is linked to more than one ticket":
        "SELECT COUNT(*) FROM (SELECT allocation_id FROM maintenance WHERE allocation_id IS NOT NULL "
        "GROUP BY allocation_id HAVING COUNT(*) > 1) x",
}


def column_exists(cur, db, table, column) -> bool:
    cur.execute("SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=%s AND table_name=%s "
                "AND column_name=%s", (db, table, column))
    return cur.fetchone()[0] > 0


def run_file(cur, name):
    stmts = split_statements((ROOT / "database" / name).read_text(encoding="utf-8"))
    for s in stmts:
        cur.execute(s)
    return len(stmts)


def migrate(db: str) -> int:
    if not SAFE_NAME.match(db):
        raise ValueError("unsafe database name")
    conn = pymysql.connect(**connection_settings(), database=db, autocommit=True)
    with conn.cursor() as cur:
        if not column_exists(cur, db, "allocations", "resource_id"):
            print(f"'{db}' is already on the 3NF schema - nothing to do.")
            return 0
        print("Checking that the change is lossless ...")
        for label, sql in LOSSLESS_CHECKS.items():
            cur.execute(sql)
            bad = cur.fetchone()[0]
            print(f"  {label}: {bad}")
            if bad:
                print("Aborting: data would be lost. No changes were made.")
                return 1
        cur.execute("SELECT COUNT(*) FROM maintenance WHERE allocation_id IS NOT NULL")
        links = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM allocations")
        allocs = cur.fetchone()[0]

        script = (ROOT / "database" / "migrations" / "001_normalize_3nf.sql").read_text(encoding="utf-8")
        for stmt in split_statements(script):
            if stmt.startswith("ALTER TABLE allocations DROP COLUMN resource_id"):
                # drop the helper index MySQL created for the old composite foreign key, if any
                cur.execute("SELECT DISTINCT index_name FROM information_schema.statistics WHERE table_schema=%s "
                            "AND table_name='allocations' AND column_name='resource_id'", (db,))
                for (idx,) in cur.fetchall():
                    if idx != "PRIMARY":
                        cur.execute(f"ALTER TABLE allocations DROP INDEX `{idx}`")
                        print(f"  dropped index {idx}")
            cur.execute(stmt)
        print("  structure migrated")
        for name in ("03_views.sql", "04_triggers.sql", "05_procedures.sql"):
            print(f"  re-created {name} ({run_file(cur, name)} statements)")

        cur.execute("SELECT COUNT(*) FROM damage_reports")
        moved = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM allocations")
        allocs_after = cur.fetchone()[0]
        print(f"Ticket links moved to damage_reports: {moved} of {links}")
        print(f"Allocations preserved: {allocs_after} of {allocs}")
        ok = moved == links and allocs_after == allocs
        print("Migration complete." if ok else "WARNING: counts differ - restore the backup.")
        return 0 if ok else 1


def main() -> int:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=os.getenv("DB_NAME", "reloop"))
    args = ap.parse_args()
    try:
        return migrate(args.db)
    except pymysql.MySQLError as exc:
        print(f"MySQL error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
