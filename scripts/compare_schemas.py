"""Compare two ReLoop databases: structure (columns, keys, constraints, indexes,
views, triggers, routines) and data (every table, ignoring auto timestamps).
    .\.venv\Scripts\python.exe scripts\compare_schemas.py reloop reloop_test"""
import sys
from pathlib import Path

import pymysql

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scripts.setup_db import connection_settings  # noqa: E402

QUERIES = {
    "columns": "SELECT table_name, column_name, column_type, is_nullable, column_default, column_key "
               "FROM information_schema.columns WHERE table_schema=%s AND table_name NOT LIKE 'v\_%%' ORDER BY 1, 2",
    "constraints": "SELECT table_name, constraint_name, constraint_type FROM information_schema.table_constraints "
                   "WHERE table_schema=%s ORDER BY 1, 2",
    "fk rules": "SELECT constraint_name, table_name, referenced_table_name, update_rule, delete_rule "
                "FROM information_schema.referential_constraints WHERE constraint_schema=%s ORDER BY 1",
    "checks": "SELECT constraint_name, check_clause FROM information_schema.check_constraints "
              "WHERE constraint_schema=%s ORDER BY 1",
    "indexes": "SELECT table_name, index_name, seq_in_index, column_name, non_unique FROM information_schema.statistics "
               "WHERE table_schema=%s ORDER BY 1, 2, 3",
    "views": "SELECT table_name FROM information_schema.views WHERE table_schema=%s ORDER BY 1",
    "triggers": "SELECT trigger_name, event_object_table, action_timing, event_manipulation "
                "FROM information_schema.triggers WHERE trigger_schema=%s ORDER BY 1",
    "routines": "SELECT routine_name, routine_type FROM information_schema.routines WHERE routine_schema=%s ORDER BY 1",
}


def main(a, b):
    conn = pymysql.connect(**connection_settings())
    cur = conn.cursor()
    same = True
    for label, sql in QUERIES.items():
        cur.execute(sql, (a,)); ra = cur.fetchall()
        cur.execute(sql, (b,)); rb = cur.fetchall()
        ok = ra == rb
        same &= ok
        print(f"  {label:<12} {'identical' if ok else 'DIFFERENT'} ({len(ra)} rows)")
        if not ok:
            for row in sorted(set(ra) ^ set(rb))[:10]:
                print("     diff:", row)
    cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=%s AND table_type='BASE TABLE' "
                "ORDER BY 1", (a,))
    for (table,) in cur.fetchall():
        cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s "
                    "AND column_name NOT IN ('created_at') ORDER BY ordinal_position", (a, table))
        cols = ", ".join(f"`{c}`" for (c,) in cur.fetchall())
        cur.execute(f"SELECT COUNT(*) FROM (SELECT {cols} FROM `{a}`.`{table}` UNION "
                    f"SELECT {cols} FROM `{b}`.`{table}`) u")
        union = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{a}`.`{table}`"); na = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM `{b}`.`{table}`"); nb = cur.fetchone()[0]
        ok = na == nb == union
        same &= ok
        print(f"  data {table:<15} {'identical' if ok else 'DIFFERENT'} ({na} vs {nb} rows)")
    print("RESULT:", "IDENTICAL" if same else "DIFFERENCES FOUND")
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
