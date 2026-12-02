#!/usr/bin/env python3
"""Run a .sql file statement by statement on a (serverless) SQL warehouse, replacing ${CATALOG}/${SCHEMA}.

  python run_sql.py sql/02_rollup.sql --http-path /sql/1.0/warehouses/<serverless_id> \
      --catalog <catalog> --schema <schema>

Do NOT point this at the Lakehouse//RT warehouse for DDL, OPTIMIZE or writes: RT is read-only + CTAS.
Statements are split on ';' at end of line; lines starting with '--' are comments.
"""
import argparse
import re
import sys
import time

import poc_common as pc


def split_statements(text: str):
    cleaned = "\n".join(l for l in text.splitlines() if not l.strip().startswith("--"))
    return [s.strip() for s in re.split(r";\s*(?:\n|$)", cleaned) if s.strip()]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--http-path", required=True)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--schema", required=True)
    ap.add_argument("--kernel", choices=["auto", "on", "off"], default="off")
    ap.add_argument("--ignore-errors", action="store_true")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="extra placeholder replaced as-is, e.g. --set '<admin_group>=data-admins'")
    a = ap.parse_args()
    if "<" in a.catalog:
        sys.exit("Pass a real --catalog.")
    text = open(a.file, encoding="utf-8").read().replace("${CATALOG}", a.catalog).replace("${SCHEMA}", a.schema)
    for kv in a.set:
        k, v = kv.split("=", 1)
        text = text.replace(k, v)
    conn = pc.connect(a.http_path, a.kernel, statement_timeout_s=3600)
    failures = 0
    with conn.cursor() as cur:
        for stmt in split_statements(text):
            t = time.time()
            try:
                cur.execute(stmt)
                print(f"OK   {time.time() - t:6.1f}s  {stmt.splitlines()[0][:90]}")
            except Exception as e:  # noqa: BLE001
                failures += 1
                print(f"FAIL {time.time() - t:6.1f}s  {stmt.splitlines()[0][:90]}\n     {str(e)[:300]}")
                if not a.ignore_errors:
                    sys.exit(1)
    conn.close()
    sys.exit(1 if failures and not a.ignore_errors else 0)


if __name__ == "__main__":
    main()
