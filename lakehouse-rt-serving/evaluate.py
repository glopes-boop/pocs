#!/usr/bin/env python3
"""Apply the POC success / fail thresholds to the measured results and print a verdict table.

  python evaluate.py \
      --rt results/run_rt_<ts>/summary.csv \
      --baseline results/run_baseline_<ts>/summary.csv \
      --freshness results/run_freshness_insert_<ts>.json \
      --cost-rt-per-1k <usd_list_per_1k_queries of the RT warehouse> \
      --cost-baseline-per-1k <same for the baseline> \
      --parity pass

Thresholds live in THRESHOLDS below and are mirrored in the README ("Critérios de sucesso").
Latencies are CLIENT-side (include network and driver). Change the numbers here AND in the README
if you want to use stricter ones for your own SLA.
"""
import argparse
import csv
import json
import sys

THRESHOLDS = {
    "mix_p95_ms_c50": 1000,        # C1  sub-second claim in the RT docs
    "mix_err_rate_c50": 0.005,     # C1
    "q01_p50_ms_c50": 150,         # C2  vendor case: lookups 50-60 ms server-side; +network/driver margin
    "q01_p95_ms_c50": 400,         # C2
    "mix_p95_ms_c300": 2000,       # C3
    "mix_err_rate_c300": 0.01,     # C3
    "qps_no_collapse": 0.8,        # C3  QPS at c=300 >= 0.8 x best QPS seen in the ramp
    "p95_ratio_vs_baseline": 0.5,  # C4  RT p95 <= 50% of baseline p95 (c=50 and c=300)
    "cost_ratio_vs_baseline": 0.5, # C5  RT cost per 1k queries <= 50% of baseline (vendor claim: ~1/7)
    "cost_ratio_stretch": 1 / 5,   # C5  stretch: >= 5x cheaper
    "fresh_p95_s": 10,             # C6  docs: "a few seconds"
    "fresh_max_s": 30,             # C6
}


def load(path):
    rows = {}
    with open(path) as f:
        for r in csv.DictReader(f):
            rows[(int(r["concurrency"]), r["query"])] = {k: (float(v) if k not in ("label", "query") else v) for k, v in r.items()}
    return rows


def get(rows, c, q="ALL"):
    return rows.get((c, q))


def check(name, ok, detail):
    return {"id": name, "ok": ok, "detail": detail}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rt", required=True)
    ap.add_argument("--baseline")
    ap.add_argument("--freshness")
    ap.add_argument("--cost-rt-per-1k", type=float)
    ap.add_argument("--cost-baseline-per-1k", type=float)
    ap.add_argument("--parity", choices=["pass", "fail"])
    a = ap.parse_args()
    T = THRESHOLDS
    rt = load(a.rt)
    base = load(a.baseline) if a.baseline else {}
    out = []

    r50 = get(rt, 50)
    q50 = get(rt, 50, "q01_point_account")
    if r50:
        out.append(check("C1 mix p95 @50", r50["p95_ms"] <= T["mix_p95_ms_c50"] and r50["err_rate"] <= T["mix_err_rate_c50"],
                         f"p95={r50['p95_ms']} ms (<= {T['mix_p95_ms_c50']}), err={r50['err_rate']:.2%} (<= {T['mix_err_rate_c50']:.1%})"))
    else:
        out.append(check("C1 mix p95 @50", False, "no c=50 step in the RT run"))
    if q50:
        out.append(check("C2 point lookup @50", q50["p50_ms"] <= T["q01_p50_ms_c50"] and q50["p95_ms"] <= T["q01_p95_ms_c50"],
                         f"p50={q50['p50_ms']} (<= {T['q01_p50_ms_c50']}), p95={q50['p95_ms']} (<= {T['q01_p95_ms_c50']})"))
    else:
        out.append(check("C2 point lookup @50", False, "no q01 data at c=50"))
    r300 = get(rt, 300)
    if r300:
        best_qps = max(v["qps"] for (c, q), v in rt.items() if q == "ALL")
        ok = (r300["p95_ms"] <= T["mix_p95_ms_c300"] and r300["err_rate"] <= T["mix_err_rate_c300"]
              and r300["qps"] >= T["qps_no_collapse"] * best_qps)
        out.append(check("C3 c=300", ok, f"p95={r300['p95_ms']} (<= {T['mix_p95_ms_c300']}), err={r300['err_rate']:.2%} "
                                         f"(<= {T['mix_err_rate_c300']:.0%}), qps={r300['qps']} vs best {best_qps}"))
    else:
        out.append(check("C3 c=300", False, "ramp did not reach c=300 (aborted or not requested)"))
    if base:
        for c in (50, 300):
            b, r = get(base, c), get(rt, c)
            if r and b and b["n_ok"] > 0:
                ok = r["p95_ms"] <= T["p95_ratio_vs_baseline"] * b["p95_ms"]
                out.append(check(f"C4 vs baseline @{c}", ok, f"RT p95={r['p95_ms']} vs baseline p95={b['p95_ms']} (ratio {r['p95_ms'] / b['p95_ms']:.2f}, <= {T['p95_ratio_vs_baseline']})"))
            elif not r:
                out.append(check(f"C4 vs baseline @{c}", False, "no RT data at this step"))
            elif r and (not b or b["n_ok"] == 0):
                out.append(check(f"C4 vs baseline @{c}", True, "baseline did not complete this step (aborted/errors): counts as RT win; say so in the report"))
    else:
        out.append(check("C4 vs baseline", False, "no baseline run given"))
    if a.cost_rt_per_1k and a.cost_baseline_per_1k:
        ratio = a.cost_rt_per_1k / a.cost_baseline_per_1k
        out.append(check("C5 cost per 1k", ratio <= T["cost_ratio_vs_baseline"],
                         f"RT/baseline = {ratio:.2f} (<= {T['cost_ratio_vs_baseline']}); stretch (<= {T['cost_ratio_stretch']:.2f}): {'yes' if ratio <= T['cost_ratio_stretch'] else 'no'}; "
                         f"vendor case: ~0.14"))
    else:
        out.append(check("C5 cost per 1k", False, "no cost numbers given"))
    if a.freshness:
        s = json.load(open(a.freshness))["summary"]
        ok = s["rt_missed_within_timeout"] == 0 and s["rt_p95_s"] is not None and s["rt_p95_s"] <= T["fresh_p95_s"] and s["rt_max_s"] <= T["fresh_max_s"]
        out.append(check("C6 freshness", ok, f"p95={s['rt_p95_s']} s (<= {T['fresh_p95_s']}), max={s['rt_max_s']} s (<= {T['fresh_max_s']}), missed={s['rt_missed_within_timeout']}"))
    else:
        out.append(check("C6 freshness", False, "no freshness result given"))
    if a.parity:
        out.append(check("C7 parity", a.parity == "pass", f"result hashes identical on both warehouses: {a.parity}"))
    else:
        out.append(check("C7 parity", False, "no parity result given"))

    print("| Check | Result | Detail |\n|---|---|---|")
    for r in out:
        print(f"| {r['id']} | {'PASS' if r['ok'] else 'FAIL'} | {r['detail']} |")
    by = {r["id"].split()[0]: r["ok"] for r in out}
    c4 = all(r["ok"] for r in out if r["id"].startswith("C4"))
    must = by.get("C1") and by.get("C2") and by.get("C6") and by.get("C7")
    full = must and by.get("C3") and c4 and by.get("C5")
    verdict = "GO" if full else ("PARTIAL (serve only up to the concurrency / query types that passed)" if must else "NO-GO")
    print(f"\nTrack A verdict: {verdict}")
    sys.exit(0 if full else 1)


if __name__ == "__main__":
    main()
