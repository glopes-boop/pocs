#!/usr/bin/env python3
"""Track B scoring: compare filled tables with sample/truth_b.csv and evaluate the GO / NO-GO checks.

  python track_b/score_table.py --run out/run_b --truth sample/truth_b.csv --schema sample/schema_b.json
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
from fill_table import normalize  # noqa: E402
from cwt.text import load_docs  # noqa: E402


def same(attr, got, want):
    g, w = normalize(attr, got), normalize(attr, want)
    if g is None or w is None:
        return False
    if attr["type"] == "numeric":
        return abs(g - w) <= 0.01 * max(1.0, abs(w))
    return g == w


def pct(x):
    return "-" if x is None else f"{100 * x:.1f}%"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="out/run_b")
    ap.add_argument("--truth", default="sample/truth_b.csv")
    ap.add_argument("--schema", default="sample/schema_b.json")
    ap.add_argument("--corpus", default="sample/corpus_b")
    ap.add_argument("--design", default="p3")
    a = ap.parse_args()
    attrs = {x["name"]: x for x in json.load(open(a.schema))["attributes"]}
    doc_text = {d.id: d.text.lower() for d in load_docs(a.corpus)}
    truth = {(r["entity"], r["attribute"]): r["value"] for r in csv.DictReader(open(a.truth))}
    pipes = [p for p in ("p1", "p2", "p3") if os.path.exists(os.path.join(a.run, p, "table.csv"))]
    R = {}
    for p in pipes:
        rows = list(csv.DictReader(open(os.path.join(a.run, p, "table.csv"))))
        stats = json.load(open(os.path.join(a.run, p, "stats.json")))
        ents = sorted({r["entity"] for r in rows})
        per_attr = defaultdict(lambda: [0, 0])
        by_diff = defaultdict(lambda: [0, 0])
        by_ts = defaultdict(lambda: [0, 0])
        fills = correct_fills = nulls = null_ok = 0
        row_ok = defaultdict(lambda: True)
        conf = defaultdict(lambda: [0, 0])
        lit_ok = lit_n = prov = 0
        for r in rows:
            at = attrs[r["attribute"]]
            want = truth.get((r["entity"], r["attribute"]), "")
            got = r["value"]
            if want == "":
                nulls += 1
                if got == "":
                    null_ok += 1
                else:
                    row_ok[r["entity"]] = False
                    fills += 1
                continue
            ok = got != "" and same(at, got, want)
            per_attr[r["attribute"]][0] += ok
            per_attr[r["attribute"]][1] += 1
            by_diff[at["difficulty"]][0] += ok
            by_diff[at["difficulty"]][1] += 1
            by_ts[at["time_sensitive"]][0] += ok
            by_ts[at["time_sensitive"]][1] += 1
            if got != "":
                fills += 1
                correct_fills += ok
                conf[r["confidence"]][0] += ok
                conf[r["confidence"]][1] += 1
            if not ok:
                row_ok[r["entity"]] = False
        for r in rows:
            if r["value"] != "":
                srcs = [s for s in r["sources"].split("|") if s]
                prov += bool(srcs)
                at = attrs[r["attribute"]]
                if at.get("literal", at["type"] in ("categorical", "date")) and not int(r["derived"] or 0):
                    lit_n += 1
                    v = normalize(at, r["value"])
                    needle = str(int(v)) if at["type"] == "numeric" and float(v) == int(v) else str(v)
                    lit_ok += any(needle in doc_text.get(s, "") for s in srcs)
        n_filled_all = sum(1 for r in rows if r["value"] != "")
        accs = [c / n for c, n in per_attr.values() if n]
        R[p] = {
            "accuracy": sum(accs) / len(accs), "density": n_filled_all / len(rows),
            "precision": correct_fills / fills if fills else None, "null_recall": null_ok / nulls if nulls else None,
            "full_rows": sum(1 for e in ents if row_ok[e]) / len(ents), "searches": stats["searches"],
            "llm_calls": stats["llm_calls"], "tokens": stats["prompt_tokens"] + stats["completion_tokens"],
            "easy": by_diff["easy"][0] / max(1, by_diff["easy"][1]), "medium": by_diff["medium"][0] / max(1, by_diff["medium"][1]),
            "hard": by_diff["hard"][0] / max(1, by_diff["hard"][1]),
            "ts": by_ts[True][0] / max(1, by_ts[True][1]),
            "prov": prov / max(1, n_filled_all), "lit": (lit_ok / lit_n) if lit_n else None,
            "conf": {k: (v[0] / v[1], v[1]) for k, v in conf.items()}, "per_attr": {k: c / n for k, (c, n) in per_attr.items()},
        }
    out = ["# Track B results", "", "| metric | " + " | ".join(pipes) + " |", "|---|" + "---|" * len(pipes)]
    rows_def = [("cell accuracy (attribute-averaged, empty = wrong)", "accuracy", pct), ("output density", "density", pct),
                ("precision of filled cells", "precision", pct), ("null recall (no value -> left empty)", "null_recall", pct),
                ("fully-correct rows", "full_rows", pct), ("accuracy easy", "easy", pct), ("accuracy medium", "medium", pct),
                ("accuracy hard", "hard", pct), ("accuracy time-sensitive attributes", "ts", pct),
                ("filled cells with a source", "prov", pct), ("value literally in cited doc (categorical/date/retention)", "lit", pct),
                ("searches", "searches", str), ("LLM calls", "llm_calls", str), ("tokens", "tokens", str)]
    for label, key, f in rows_def:
        out.append(f"| {label} | " + " | ".join(f(R[p][key]) for p in pipes) + " |")
    out += ["", "## Accuracy per attribute", "", "| attribute | difficulty | " + " | ".join(pipes) + " |", "|---|---|" + "---|" * len(pipes)]
    for name, at in attrs.items():
        out.append(f"| {name} | {at['difficulty']} | " + " | ".join(pct(R[p]["per_attr"].get(name)) for p in pipes) + " |")
    out += ["", "## Confidence calibration (accuracy of filled cells by confidence)", "", "| pipeline | high | medium | low |", "|---|---|---|---|"]
    for p in pipes:
        c = R[p]["conf"]
        out.append(f"| {p} | " + " | ".join(f"{pct(c[k][0])} (n={c[k][1]})" if k in c else "-" for k in ("high", "medium", "low")) + " |")
    checks = []
    D = a.design
    if D in R:
        d = R[D]
        if "p1" in R:
            checks.append(("B1 accuracy: design >= P1 - 1.0 pt", d["accuracy"] >= R["p1"]["accuracy"] - 0.01, f"{pct(d['accuracy'])} vs {pct(R['p1']['accuracy'])}"))
            checks.append(("B2 searches: design <= 75% of P1", d["searches"] <= 0.75 * R["p1"]["searches"], f"{d['searches']} vs {R['p1']['searches']} ({d['searches'] / R['p1']['searches']:.0%})"))
            checks.append(("B5 fully-correct rows: design >= P1", d["full_rows"] >= R["p1"]["full_rows"], f"{pct(d['full_rows'])} vs {pct(R['p1']['full_rows'])}"))
            checks.append(("B6 LLM calls: design <= P1", d["llm_calls"] <= R["p1"]["llm_calls"], f"{d['llm_calls']} vs {R['p1']['llm_calls']}"))
            checks.append(("B7 time-sensitive accuracy: design >= P1 - 10 pts", d["ts"] >= R["p1"]["ts"] - 0.10, f"{pct(d['ts'])} vs {pct(R['p1']['ts'])}"))
        if "p2" in R:
            checks.append(("B1b accuracy: design >= P2 + 8 pts", d["accuracy"] >= R["p2"]["accuracy"] + 0.08, f"{pct(d['accuracy'])} vs {pct(R['p2']['accuracy'])}"))
        checks.append(("B3 precision of filled cells >= 93%", d["precision"] is not None and d["precision"] >= 0.93, pct(d["precision"])))
        checks.append(("B3b null recall >= 90%", d["null_recall"] is not None and d["null_recall"] >= 0.90, pct(d["null_recall"])))
        checks.append(("B4 every filled cell has a source (100%)", d["prov"] >= 0.999, pct(d["prov"])))
        checks.append(("B4b value literally in cited doc >= 97%", d["lit"] is not None and d["lit"] >= 0.97, pct(d["lit"])))
        hi = d["conf"].get("high")
        lo = d["conf"].get("low")
        if hi:
            checks.append(("B8 calibration: accuracy of 'high' confidence >= 95%", hi[0] >= 0.95, f"{pct(hi[0])} (n={hi[1]})"))
    out += ["", "## Success criteria", "", "| check | result | value |", "|---|---|---|"]
    for n, ok, v in checks:
        out.append(f"| {n} | {'PASS' if ok else 'FAIL'} | {v} |")
    must = [c for c in checks if c[0].split()[0] in ("B1", "B2", "B3", "B3b", "B4", "B4b")]
    out += ["", f"**Decision:** {'GO - use ' + D + ' as the extraction pipeline' if must and all(c[1] for c in must) else 'NO-GO / investigate (see failed checks)'}", ""]
    txt = "\n".join(out)
    open(os.path.join(a.run, "report.md"), "w").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
