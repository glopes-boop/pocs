#!/usr/bin/env python3
"""Track A, step 3: aggregate results.jsonl into tables, paired bootstrap CIs and the GO / NO-GO checks.

  python track_a/score_report.py --run out/run_a --wiki out/wiki --design wiki_raw --baseline hybrid
"""
import argparse
import json
import os
import random
from collections import defaultdict


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def pct(x):
    return "-" if x is None else f"{100 * x:.0f}%"


def f2(x):
    return "-" if x is None else f"{x:.2f}"


def boot(diffs, b=5000, seed=7):
    if len(diffs) < 3:
        return None
    rnd = random.Random(seed)
    ms = sorted(sum(rnd.choice(diffs) for _ in diffs) / len(diffs) for _ in range(b))
    return ms[int(0.025 * b)], ms[int(0.975 * b)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="out/run_a")
    ap.add_argument("--wiki", default="out/wiki")
    ap.add_argument("--design", default="wiki_raw")
    ap.add_argument("--baseline", default="hybrid")
    ap.add_argument("--budget-tolerance", type=float, default=0.10)
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(os.path.join(a.run, "results.jsonl"))]
    conds = list(dict.fromkeys(r["cond"] for r in rows))
    by = defaultdict(dict)  # (cond, class) -> qid -> rec
    for r in rows:
        by[(r["cond"], r["class"])][r["qid"]] = r
        by[(r["cond"], "answerable")][r["qid"]] = r if r["class"] != "none" else by[(r["cond"], "answerable")].get(r["qid"])
    for c in conds:
        by[(c, "answerable")] = {q: r for q, r in by[(c, "answerable")].items() if r}

    out = ["# Track A results", ""]
    for cls in ("single", "cross", "none"):
        out += [f"## Class: {cls}", ""]
        if cls == "none":
            out += ["| condition | n | correct refusal | fabrication | ctx tokens |", "|---|---|---|---|---|"]
            for c in conds:
                rs = list(by[(c, cls)].values())
                if not rs:
                    continue
                out.append(f"| {c} | {len(rs)} | {pct(mean([1.0 if r['refusal'] else 0.0 for r in rs]))} | "
                           f"{pct(mean([1.0 if (not r['refusal'] and not r['flagged']) else 0.0 for r in rs]))} | {mean([r['ctx_tokens'] for r in rs]):.0f} |")
            out.append("")
            continue
        out += ["| condition | n | score (1-10) | facts in answer | facts in ctx | gold docs in ctx | grounded | fabrication | cite precision | cite recall | ctx tok | LLM calls | billed tok |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for c in conds:
            rs = list(by[(c, cls)].values())
            if not rs:
                continue
            out.append("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {:.0f} | {:.1f} | {:.0f} |".format(
                c, len(rs), f2(mean([r["score"] for r in rs])), pct(mean([r["fact_in_answer"] for r in rs])),
                pct(mean([r["fact_in_ctx"] for r in rs])), pct(mean([r["gold_in_ctx"] for r in rs])),
                pct(mean([1.0 if r["grounded"] else 0.0 for r in rs])),
                pct(mean([1.0 if (not r["grounded"] and not r["flagged"] and not r["refusal"]) else 0.0 for r in rs])),
                pct(mean([r.get("cite_precision") for r in rs])), pct(mean([r.get("cite_recall") for r in rs])),
                mean([r["ctx_tokens"] for r in rs]), mean([r["llm_calls"] for r in rs]), mean([r["billed_tokens"] for r in rs])))
        out.append("")

    # ---------------- paired differences
    def paired(cls, metric, d, b):
        A, B = by[(d, cls)], by[(b, cls)]
        diffs = [A[q][metric] - B[q][metric] for q in A if q in B and A[q][metric] is not None and B[q][metric] is not None]
        return (sum(diffs) / len(diffs) if diffs else None), boot(diffs), len(diffs)

    out += [f"## Paired difference: {a.design} minus {a.baseline}", "", "| class | metric | diff | 95% CI | n |", "|---|---|---|---|---|"]
    for cls in ("single", "cross"):
        for m in ("score", "fact_in_answer", "fact_in_ctx", "gold_in_ctx"):
            if a.design in conds and a.baseline in conds:
                d, ci, n = paired(cls, m, a.design, a.baseline)
                out.append(f"| {cls} | {m} | {'-' if d is None else f'{d:+.3f}'} | {'-' if ci is None else f'[{ci[0]:+.3f}, {ci[1]:+.3f}]'} | {n} |")
    out.append("")

    # ---------------- criteria
    checks = []
    D, B = a.design, a.baseline
    if D in conds and B in conds:
        d_fc, ci_fc, _ = paired("cross", "fact_in_ctx", D, B)
        d_sc, _, _ = paired("cross", "score", D, B)
        d_ss, _, _ = paired("single", "score", D, B)
        checks.append(("A1 cross-topic: facts in context vs baseline >= +10 pts", d_fc is not None and d_fc >= 0.10, f"{d_fc:+.3f}" if d_fc is not None else "-"))
        checks.append(("A1b cross-topic: judge score vs baseline >= -0.2 (non-inferior)", d_sc is not None and d_sc >= -0.2, f"{d_sc:+.2f}" if d_sc is not None else "-"))
        checks.append(("A2 single-topic: judge score vs baseline >= -0.3 (no regression)", d_ss is not None and d_ss >= -0.3, f"{d_ss:+.2f}" if d_ss is not None else "-"))
        ans = list(by[(D, "answerable")].values())
        none = list(by[(D, "none")].values())
        gr = mean([1.0 if r["grounded"] else 0.0 for r in ans])
        fab = mean([1.0 if (not r["grounded"] and not r["flagged"] and not r["refusal"]) else 0.0 for r in ans + none])
        checks.append(("A3 grounded >= 95% on answerable", gr is not None and gr >= 0.95, pct(gr)))
        checks.append(("A3b fabrication <= 2% (all questions)", fab is not None and fab <= 0.02, pct(fab)))
        if none:
            cr = mean([1.0 if r["refusal"] else 0.0 for r in none])
            checks.append(("A3c correct refusal on unanswerable >= 90%", cr >= 0.9, pct(cr)))
        cp = mean([r.get("cite_precision") for r in ans])
        checks.append(("A4 citation precision >= 90%", cp is not None and cp >= 0.9, pct(cp)))
        inv = sum(len(r["invalid_ids"]) for r in ans + none)
        checks.append(("A4b invalid citation ids == 0", inv == 0, str(inv)))
        ns = sum(r["num_supported"] for r in ans)
        nt = sum(r["num_sentences"] for r in ans)
        checks.append(("A4c numbers in cited sentences found in the cited doc >= 95%", nt > 0 and ns / nt >= 0.95, f"{ns}/{nt}"))
        tD = mean([r["ctx_tokens"] for r in ans + none])
        tB = mean([r["ctx_tokens"] for r in list(by[(B, 'answerable')].values()) + list(by[(B, 'none')].values())])
        checks.append((f"A5 matched budget: ctx tokens <= baseline +{int(a.budget_tolerance * 100)}%", tD <= tB * (1 + a.budget_tolerance), f"{tD:.0f} vs {tB:.0f}"))
        cD = mean([r["billed_tokens"] for r in ans + none])
        cB = mean([r["billed_tokens"] for r in list(by[(B, 'answerable')].values()) + list(by[(B, 'none')].values())])
        checks.append(("A5b billed tokens per question <= 1.5x baseline", cD <= 1.5 * cB, f"{cD:.0f} vs {cB:.0f} ({cD / cB:.2f}x)"))
    lp = os.path.join(a.wiki, "lint.json")
    if os.path.exists(lp):
        L = json.load(open(lp))
        checks.append(("A6 wiki lint: broken links == 0", L["broken_links"] == 0, str(L["broken_links"])))
        checks.append(("A6b wiki lint: invalid citation rate <= 2%", L["invalid_citation_rate"] <= 0.02, f"{L['invalid_citation_rate']:.1%}"))
        checks.append(("A6c wiki lint: uncited bullets <= 5%", L["uncited_bullet_rate"] <= 0.05, f"{L['uncited_bullet_rate']:.1%}"))
    if os.path.exists(lp):
        checks.append(("A6d wiki lint: bullets with a number not found in the cited doc <= 5%", L["unsupported_number_rate"] <= 0.05, f"{L['unsupported_number_rate']:.1%}"))
    if os.path.exists(lp):
        checks.append(("A6e wiki compile recall: numbers of the sources present in the pages >= 80%", L.get("number_recall", 0) >= 0.8, f"{L.get('number_recall', 0):.1%}"))
    out += ["## Success criteria", "", "| check | result | value |", "|---|---|---|"]
    for name, ok, val in checks:
        out.append(f"| {name} | {'PASS' if ok else 'FAIL'} | {val} |")
    must = [c for c in checks if c[0].split()[0] in ("A1", "A2", "A3", "A3b", "A4", "A6", "A6d", "A6e")]
    out += ["", f"**Decision:** {'GO - adopt ' + D + ' as the structure-at-ingestion layer' if all(c[1] for c in must) else 'NO-GO - keep ' + B + ' (see failed checks)'}"]
    out.append("")
    txt = "\n".join(out)
    open(os.path.join(a.run, "report.md"), "w").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
