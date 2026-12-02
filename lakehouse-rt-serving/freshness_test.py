#!/usr/bin/env python3
"""Freshness test: how long after a write commits on a Delta table does the Lakehouse//RT read see it?

The RT docs say results can lag the latest commits "by a few seconds" (cached table metadata).
This script measures that lag, trial by trial:

  1. WRITER (serverless SQL warehouse) commits a row (insert mode) or bumps a version (update mode).
  2. The moment the write call returns (commit acknowledged) we start a stopwatch.
  3. READER (RT warehouse) polls every --poll-ms until it sees the new value.
  4. lag = time when the reader first saw it - time when the writer was acknowledged.
Optionally a CONTROL reader (normal serverless warehouse) is measured the same way, in the same trial.

Everything runs on one machine and one clock, so there is no clock skew. The lag includes one poll
interval + one reader round trip: report it as an upper bound (subtract your p50 point-lookup latency
for a tighter estimate).

  python freshness_test.py --catalog <catalog> --schema <schema> \
      --writer-http-path /sql/1.0/warehouses/<serverless_id> \
      --reader-http-path /sql/1.0/warehouses/<rt_id> \
      --control-http-path /sql/1.0/warehouses/<baseline_id> --trials 30 --mode insert
"""
import argparse
import csv
import datetime as dt
import json
import os
import statistics
import sys
import time
import uuid

import poc_common as pc

HERE = os.path.dirname(os.path.abspath(__file__))


def pct(vals, p):
    return pc.percentile(sorted(vals), p)


def poll_both(readers, sql, params, check, deadline, poll_s):
    """Poll all readers in turn (same stopwatch) until each has seen the write or the deadline passes.

    readers: dict name -> cursor. Returns dict name -> perf_counter() when first seen (or None)."""
    seen = {name: None for name in readers}
    while time.perf_counter() < deadline and any(v is None for v in seen.values()):
        for name, cur in readers.items():
            if seen[name] is not None:
                continue
            cur.execute(sql, parameters=params)
            if check(cur.fetchall()):
                seen[name] = time.perf_counter()
        time.sleep(poll_s)
    return seen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", required=True)
    ap.add_argument("--schema", default=os.getenv("POC_SCHEMA", "lakehouse_rt_poc"))
    ap.add_argument("--writer-http-path", required=True, help="serverless SQL warehouse (RT cannot INSERT/UPDATE)")
    ap.add_argument("--reader-http-path", required=True, help="Lakehouse//RT warehouse")
    ap.add_argument("--control-http-path", help="optional: normal serverless warehouse as a control reader")
    ap.add_argument("--reader-kernel", choices=["auto", "on", "off"], default="auto")
    ap.add_argument("--control-kernel", choices=["auto", "on", "off"], default="off")
    ap.add_argument("--writer-kernel", choices=["auto", "on", "off"], default="off")
    ap.add_argument("--mode", choices=["insert", "update"], default="insert")
    ap.add_argument("--trials", type=int, default=30)
    ap.add_argument("--spacing-s", type=float, default=3.0, help="pause between trials")
    ap.add_argument("--poll-ms", type=int, default=100)
    ap.add_argument("--timeout-s", type=float, default=60.0)
    ap.add_argument("--out", default=os.path.join(HERE, "results"))
    a = ap.parse_args()
    if "<" in a.catalog:
        sys.exit("Pass a real --catalog.")

    table = f"`{a.catalog}`.`{a.schema}`.freshness_probe"
    writer = pc.connect(a.writer_http_path, a.writer_kernel)
    reader = pc.connect(a.reader_http_path, a.reader_kernel, statement_timeout_s=30)
    control = pc.connect(a.control_http_path, a.control_kernel) if a.control_http_path else None
    wcur, rcur = writer.cursor(), reader.cursor()
    ccur = control.cursor() if control else None

    run_id = uuid.uuid4().hex[:8]
    probe_id = f"upd_{run_id}"
    if a.mode == "update":
        wcur.execute(f"INSERT INTO {table} VALUES ('{probe_id}', 0, current_timestamp())")
        time.sleep(5)

    results = []
    poll_s = a.poll_ms / 1000.0
    for i in range(1, a.trials + 1):
        if a.mode == "insert":
            pid, version = f"ins_{run_id}_{i}", 1
            sql_w = f"INSERT INTO {table} VALUES ('{pid}', {version}, current_timestamp())"
        else:
            pid, version = probe_id, i
            sql_w = f"UPDATE {table} SET version = {version}, written_at = current_timestamp() WHERE probe_id = '{pid}'"
        wcur.execute(sql_w)
        t_ack = time.perf_counter()
        deadline = t_ack + a.timeout_s
        q = f"SELECT version FROM {table} WHERE probe_id = ?"
        check = lambda rows, v=version: bool(rows) and rows[0][0] == v  # noqa: E731
        readers = {"rt": rcur}
        if ccur:
            readers["control"] = ccur
        seen = poll_both(readers, q, [pid], check, deadline, poll_s)
        t_rt, t_ctl = seen["rt"], seen.get("control")
        row = {"trial": i, "mode": a.mode,
               "rt_lag_s": None if t_rt is None else round(t_rt - t_ack, 3),
               "control_lag_s": None if (t_ctl is None) else round(t_ctl - t_ack, 3)}
        results.append(row)
        print(row)
        time.sleep(a.spacing_s)

    rt = [r["rt_lag_s"] for r in results if r["rt_lag_s"] is not None]
    miss = sum(1 for r in results if r["rt_lag_s"] is None)
    ctl = [r["control_lag_s"] for r in results if r["control_lag_s"] is not None]
    summary = {
        "mode": a.mode, "trials": a.trials, "rt_missed_within_timeout": miss,
        "rt_p50_s": pct(rt, 50) if rt else None, "rt_p95_s": pct(rt, 95) if rt else None,
        "rt_max_s": max(rt) if rt else None, "rt_mean_s": round(statistics.mean(rt), 3) if rt else None,
        "control_p50_s": pct(ctl, 50) if ctl else None, "control_p95_s": pct(ctl, 95) if ctl else None,
        "timeout_s": a.timeout_s, "poll_ms": a.poll_ms,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    os.makedirs(a.out, exist_ok=True)
    base = os.path.join(a.out, f"run_freshness_{a.mode}_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}")
    with open(base + ".json", "w") as f:
        json.dump({"summary": summary, "trials": results}, f, indent=2)
    with open(base + ".csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        w.writeheader()
        w.writerows(results)
    print(json.dumps(summary, indent=2))
    print("written:", base + ".json")
    for c in (writer, reader, control):
        if c is not None:
            c.close()


if __name__ == "__main__":
    main()
