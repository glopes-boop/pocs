#!/usr/bin/env python3
"""Load-test harness for Lakehouse//RT (and the baseline warehouse): ramp concurrency, record
p50/p95/p99, errors and QPS. Closed-loop: each worker thread sends the next query as soon as the
previous one returns (optionally after --think-ms).

  # smoke test with no Databricks at all (fake backend, 2 short steps)
  python load_test.py run --backend fake --label selftest --steps 1,4 --step-seconds 3 --warmup-seconds 1

  # real run on the Lakehouse//RT warehouse
  python load_test.py run --label rt --http-path /sql/1.0/warehouses/<rt_warehouse_id> \
      --catalog <catalog> --schema <schema> --max-account-id 100000

  # same queries on the baseline (normal serverless SQL warehouse, Thrift path)
  python load_test.py run --label baseline --http-path /sql/1.0/warehouses/<baseline_warehouse_id> \
      --kernel off --catalog <catalog> --schema <schema> --max-account-id 100000

  # same answers on both?
  python load_test.py parity --http-path-a <rt path> --http-path-b <baseline path> --kernel-b off ...

Environment: DATABRICKS_HOST (or DATABRICKS_SERVER_HOSTNAME) and either
DATABRICKS_CLIENT_ID + DATABRICKS_CLIENT_SECRET (service principal, preferred) or DATABRICKS_TOKEN.
"""
import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import hashlib
import json
import os
import platform
import random
import sys
import threading
import time
import uuid
from collections import Counter, defaultdict
from typing import Dict, List, Optional

import poc_common as pc

HERE = os.path.dirname(os.path.abspath(__file__))


# --------------------------------------------------------------------------- backends
class SqlBackend:
    """One connection, used by one thread at a time. Reuse it for every query (docs: do not reconnect per request)."""

    def __init__(self, http_path: str, kernel: str, timeout_s: int, inline_params: bool, result_cache: str = "off"):
        extra = {"use_inline_params": "silent"} if inline_params else None
        # Result cache off by default: repeated hot-account statements would otherwise measure the cache,
        # not the engine. Whether the RT warehouse honours this setting: confirmar no workspace.
        conf = {"use_cached_result": "false"} if result_cache == "off" else None
        self.conn = pc.connect(http_path, kernel, timeout_s, extra, conf)

    def execute(self, sql: str, params: list):
        with self.conn.cursor() as cur:
            cur.execute(sql, parameters=params) if params else cur.execute(sql)
            return cur.fetchall()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


class FakeBackend:
    """Self-test backend: no network. Latency grows with the number of busy workers (queueing)."""
    busy = 0
    lock = threading.Lock()

    def __init__(self, *a, **k):
        self.rng = random.Random()

    def execute(self, sql: str, params: list):
        with FakeBackend.lock:
            FakeBackend.busy += 1
            load = FakeBackend.busy
        try:
            time.sleep(max(0.001, self.rng.gauss(0.02, 0.005)) * (1 + load / 50))
            if self.rng.random() < 0.002:
                raise RuntimeError("QUERY_RESOURCE_LIMIT_EXCEEDED simulated")
            return [(1,)]
        finally:
            with FakeBackend.lock:
                FakeBackend.busy -= 1

    def close(self):
        pass


def make_backend(args):
    if args.backend == "fake":
        return FakeBackend()
    return SqlBackend(args.http_path, args.kernel, args.statement_timeout, args.inline_params, args.result_cache)


# --------------------------------------------------------------------------- run
def worker(idx, backend_box, queries, gen_seed, args, run_id, start_evt, stop_at, t0, out, errs):
    rng = random.Random(gen_seed * 1000 + idx)
    gen = pc.ParamGen(gen_seed * 1000 + idx, args.max_account_id, args.hot_fraction, args.hot_share)
    backend = backend_box[0]
    start_evt.wait()
    while time.perf_counter() < stop_at:
        q = pc.weighted_choice(rng, queries)
        params = gen.for_query(q)
        stmt = f"/* lrt_poc run={run_id} label={args.label} q={q.name} */ {q.sql}"
        s = time.perf_counter()
        ok, ecls = True, ""
        nrows = 0
        try:
            nrows = len(backend.execute(stmt, params))
        except Exception as e:  # noqa: BLE001 - we want every failure class counted
            ok = False
            msg = f"{type(e).__name__}: {e}"
            ecls = pc.classify_error(msg)
            errs.setdefault(ecls, msg[:300])
            if ecls == "CONNECTION":
                try:
                    backend.close()
                    backend = make_backend(args)
                    backend_box[0] = backend
                except Exception:
                    time.sleep(1)
        lat_ms = (time.perf_counter() - s) * 1000.0
        out.append((s - t0, q.name, lat_ms, ok, ecls, nrows))
        if args.think_ms:
            time.sleep(args.think_ms / 1000.0)


def summarize(label, step, samples, seconds, workers) -> List[dict]:
    rows = []
    groups: Dict[str, list] = defaultdict(list)
    for (_, qn, lat, ok, ecls, _) in samples:
        groups["ALL"].append((lat, ok))
        groups[qn].append((lat, ok))
    for qn, items in sorted(groups.items()):
        lats = sorted(l for l, ok in items if ok)
        n_ok, n_err = len(lats), sum(1 for _, ok in items if not ok)
        rows.append({
            "label": label, "concurrency": step, "workers_started": workers, "query": qn,
            "n_ok": n_ok, "n_err": n_err,
            "err_rate": round(n_err / max(1, n_ok + n_err), 5),
            "qps": round(n_ok / seconds, 2),
            "p50_ms": round(pc.percentile(lats, 50), 1), "p90_ms": round(pc.percentile(lats, 90), 1),
            "p95_ms": round(pc.percentile(lats, 95), 1), "p99_ms": round(pc.percentile(lats, 99), 1),
            "max_ms": round(lats[-1], 1) if lats else float("nan"),
            "mean_ms": round(sum(lats) / len(lats), 1) if lats else float("nan"),
        })
    return rows


def cmd_run(args):
    if args.backend == "sql" and "<" in args.catalog:
        sys.exit("Pass a real --catalog (or set POC_CATALOG).")
    run_id = args.run_id or uuid.uuid4().hex[:10]
    stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    outdir = os.path.join(args.out, f"run_{args.label}_{stamp}")
    os.makedirs(outdir, exist_ok=True)

    queries = pc.parse_queries(args.queries, args.catalog, args.schema, args.table_version)
    queries = [q for q in queries if args.include_optional or not q.optional]
    if args.only:
        wanted = set(args.only.split(","))
        queries = [q for q in queries if q.name in wanted]
    if not queries:
        sys.exit("No queries selected.")
    for q in queries:
        expected = sum(5 if p == "account_ids5" else 1 for p in q.params)
        if expected != q.n_markers:
            sys.exit(f"{q.name}: {q.n_markers} '?' markers but params produce {expected} values")

    steps = [int(x) for x in args.steps.split(",")]
    print(f"run_id={run_id} label={args.label} steps={steps} queries={[q.name for q in queries]}")
    print(f"output: {outdir}")

    pool: List[list] = []  # backend boxes, reused across steps
    all_rows: List[dict] = []
    step_windows = []
    raw_path = os.path.join(outdir, "raw.csv")
    t_run_start = dt.datetime.now(dt.timezone.utc)
    with open(raw_path, "w", newline="") as rawf:
        rw = csv.writer(rawf)
        rw.writerow(["concurrency", "t_offset_s", "query", "latency_ms", "ok", "error_class", "rows", "warmup"])
        for step in steps:
            # 1) connections (not timed)
            need = step - len(pool)
            if need > 0:
                with cf.ThreadPoolExecutor(max_workers=min(32, need)) as ex:
                    futs = [ex.submit(make_backend, args) for _ in range(need)]
                    for f in futs:
                        try:
                            pool.append([f.result()])
                        except Exception as e:  # noqa: BLE001
                            print(f"  connect failed: {type(e).__name__}: {str(e)[:200]}")
            workers = min(step, len(pool))
            if workers == 0:
                sys.exit("No connection could be opened. Check host, auth, http path and grants.")
            # 2) run
            total_s = args.warmup_seconds + args.step_seconds
            samples: List[list] = [[] for _ in range(workers)]
            errs: Dict[str, str] = {}
            start_evt = threading.Event()
            t0 = time.perf_counter()
            stop_at = t0 + total_s + 0.5  # +0.5: start_evt is set just below
            threads = [threading.Thread(target=worker, args=(i, pool[i], queries, args.seed, args, run_id,
                                                              start_evt, stop_at, t0 + 0.5, samples[i], errs),
                                         daemon=True) for i in range(workers)]
            for t in threads:
                t.start()
            wall_start = dt.datetime.now(dt.timezone.utc)
            time.sleep(0.5)
            start_evt.set()
            for t in threads:
                t.join()
            wall_end = dt.datetime.now(dt.timezone.utc)
            merged = [s for lst in samples for s in lst]
            measured = [s for s in merged if s[0] >= args.warmup_seconds]
            for s in merged:
                rw.writerow([step, round(s[0], 4), s[1], round(s[2], 2), int(s[3]), s[4], s[5], int(s[0] < args.warmup_seconds)])
            rows = summarize(args.label, step, measured, args.step_seconds, workers)
            all_rows.extend(rows)
            a = next(r for r in rows if r["query"] == "ALL")
            print(f"  c={step:>3} (workers {workers:>3})  qps={a['qps']:>8}  p50={a['p50_ms']:>8}  p95={a['p95_ms']:>8}  "
                  f"p99={a['p99_ms']:>8}  err={a['n_err']}/{a['n_ok'] + a['n_err']}  {dict(Counter(e for s in measured if not s[3] for e in [s[4]]))}")
            for k, v in errs.items():
                print(f"     first {k}: {v}")
            step_windows.append({"concurrency": step, "start_utc": wall_start.isoformat(), "end_utc": wall_end.isoformat(),
                                 "sample_errors": errs})
            if a["err_rate"] > args.abort_error_rate:
                print(f"  error rate {a['err_rate']:.1%} above --abort-error-rate: stopping the ramp here.")
                break
            if args.cooldown_seconds:
                time.sleep(args.cooldown_seconds)
    t_run_end = dt.datetime.now(dt.timezone.utc)

    for box in pool:
        box[0].close()

    with open(os.path.join(outdir, "summary.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        w.writeheader()
        w.writerows(all_rows)
    meta = {
        "run_id": run_id, "label": args.label, "start_utc": t_run_start.isoformat(), "end_utc": t_run_end.isoformat(),
        "steps": step_windows, "queries": [q.name for q in queries], "step_seconds": args.step_seconds,
        "warmup_seconds": args.warmup_seconds, "python": platform.python_version(), "backend": args.backend,
        "kernel": args.kernel, "seed": args.seed, "catalog_schema": f"{args.catalog}.{args.schema}",
    }
    try:
        from importlib.metadata import version
        meta["databricks_sql_connector"] = version("databricks-sql-connector")
    except Exception:
        pass
    with open(os.path.join(outdir, "meta.json"), "w") as f:
        json.dump(meta, f, indent=2)
    print(f"\nrun_id={run_id}  (use it in sql/10_latency_from_history.sql)")
    print(f"window UTC: {meta['start_utc']} -> {meta['end_utc']}  (use it in sql/11_cost_per_1k.sql)")
    print(f"summary: {os.path.join(outdir, 'summary.csv')}")


# --------------------------------------------------------------------------- parity
def _norm(v):
    if isinstance(v, float):
        return round(v, 6)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    try:
        from decimal import Decimal
        if isinstance(v, Decimal):
            return round(float(v), 6)
    except Exception:
        pass
    return v


def cmd_parity(args):
    if "<" in args.catalog:
        sys.exit("Pass a real --catalog (or set POC_CATALOG).")
    queries = pc.parse_queries(args.queries, args.catalog, args.schema, args.table_version)
    queries = [q for q in queries if (args.include_optional or not q.optional) and q.name != "q09_heavy_scan"]
    A = SqlBackend(args.http_path_a, args.kernel_a, args.statement_timeout, False)
    B = SqlBackend(args.http_path_b, args.kernel_b, args.statement_timeout, False)
    gen = pc.ParamGen(args.seed, args.max_account_id, hot_fraction=1.0, hot_share=1.0)
    fails, total = 0, 0
    for q in queries:
        qa = qb = 0
        mism = 0
        for _ in range(args.samples):
            params = gen.for_query(q)
            ra = sorted(map(lambda r: tuple(map(_norm, r)), A.execute(q.sql, params)), key=repr)
            rb = sorted(map(lambda r: tuple(map(_norm, r)), B.execute(q.sql, params)), key=repr)
            ha = hashlib.sha256(repr(ra).encode()).hexdigest()
            hb = hashlib.sha256(repr(rb).encode()).hexdigest()
            total += 1
            if ha != hb:
                mism += 1
                fails += 1
                print(f"  MISMATCH {q.name} params={params}: A={len(ra)} rows, B={len(rb)} rows")
        print(f"{q.name:28s} samples={args.samples} mismatches={mism}")
    A.close()
    B.close()
    print(f"\nparity: {total - fails}/{total} identical")
    sys.exit(1 if fails else 0)


# --------------------------------------------------------------------------- cli
def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--catalog", default=os.getenv("POC_CATALOG", "<catalog>"))
        p.add_argument("--schema", default=os.getenv("POC_SCHEMA", "lakehouse_rt_poc"))
        p.add_argument("--queries", default=os.path.join(HERE, "sql", "queries.sql"))
        p.add_argument("--max-account-id", type=int, default=100_000, help="rows in dim_account (scale s = 100000)")
        p.add_argument("--table-version", type=int, help="Delta version of dim_account for q08 (optional)")
        p.add_argument("--include-optional", action="store_true", help="also run q08 (time travel) and q09 (heavy scan)")
        p.add_argument("--statement-timeout", type=int, default=30, help="seconds (RT default is 60, max 120)")
        p.add_argument("--seed", type=int, default=7)

    r = sub.add_parser("run", help="ramp concurrency and record latency")
    common(r)
    r.add_argument("--label", required=True, help="e.g. rt, baseline, rt_cost")
    r.add_argument("--backend", choices=["sql", "fake"], default="sql")
    r.add_argument("--http-path", help="/sql/1.0/warehouses/<id>")
    r.add_argument("--kernel", choices=["auto", "on", "off"], default="auto",
                   help="on = Statement Execution API path (RT); off = Thrift (normal warehouse); auto = connector decides")
    r.add_argument("--result-cache", choices=["off", "on"], default="off",
                   help="off (default) sets use_cached_result=false so repeated statements do not hit the result cache")
    r.add_argument("--inline-params", action="store_true", help="render params inline if native binding misbehaves")
    r.add_argument("--steps", default="1,5,10,25,50,100,200,300")
    r.add_argument("--step-seconds", type=int, default=60)
    r.add_argument("--warmup-seconds", type=int, default=10)
    r.add_argument("--cooldown-seconds", type=int, default=5)
    r.add_argument("--think-ms", type=int, default=0)
    r.add_argument("--hot-fraction", type=float, default=0.01, help="share of accounts that are 'hot'")
    r.add_argument("--hot-share", type=float, default=0.8, help="share of queries that hit hot accounts")
    r.add_argument("--abort-error-rate", type=float, default=0.25)
    r.add_argument("--only", help="comma-separated query names")
    r.add_argument("--run-id")
    r.add_argument("--out", default=os.path.join(HERE, "results"))
    r.set_defaults(fn=cmd_run)

    q = sub.add_parser("parity", help="same params on two warehouses, compare result hashes")
    common(q)
    q.add_argument("--http-path-a", required=True)
    q.add_argument("--http-path-b", required=True)
    q.add_argument("--kernel-a", choices=["auto", "on", "off"], default="auto")
    q.add_argument("--kernel-b", choices=["auto", "on", "off"], default="off")
    q.add_argument("--samples", type=int, default=20)
    q.set_defaults(fn=cmd_parity)
    return ap


if __name__ == "__main__":
    a = build_parser().parse_args()
    if a.cmd == "run" and a.backend == "sql" and not a.http_path:
        sys.exit("--http-path is required with --backend sql")
    a.fn(a)
