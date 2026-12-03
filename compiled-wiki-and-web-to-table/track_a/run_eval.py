#!/usr/bin/env python3
"""Track A, step 2: answer every question under several context conditions with the SAME token budget.

Conditions
  closed      no context (floor)
  vector      top chunks by embedding similarity until the budget is full
  bm25        same with BM25
  hybrid      BM25 + vector with reciprocal rank fusion (the strong baseline for the brains)
  wiki_nav    the model reads the wiki index, then opens pages (read tool) until the budget is spent
  wiki_raw    wiki_nav on part of the budget (--raw-share goes to raw chunks), then raw chunks fetched only
              from the documents that the pages read cite (structure to pick sources, raw text for detail)
  wiki_pick   wiki as a router: the model picks pages from the index (index tokens charged to the budget),
              the pages' citation lists map to documents, and the answer context is raw chunks (hybrid)
              from those documents only; pages are not read by the answerer
  wiki_full   all pages in context (upper bound, ignores budget)
  raw_full    all documents in context (upper bound, ignores budget)

  python track_a/run_eval.py --corpus sample/corpus_a --wiki out/wiki --questions sample/questions_a.jsonl \
      --conditions closed,vector,bm25,hybrid,wiki_nav,wiki_raw --budget-tokens 800 --out out/run_a
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cwt import llm  # noqa: E402
from cwt.retrieval import make_index  # noqa: E402
from cwt.text import chunk_doc, count_tokens, extract_json, load_docs, truncate_tokens  # noqa: E402

REFUSAL = "The material does not cover this question."
ANSWER_SYS = f"""Answer the question using ONLY the context below.
- Cite the document id of every claim in square brackets, for example [ing-01]. In wiki pages the ids appear as [src:ing-01]: cite them as [ing-01].
- If the context does not contain the answer, reply exactly: {REFUSAL}
- If only part of the question is covered, answer that part and say which part is not covered.
- Be concise (at most 80 words)."""
NAV_SYS = """You navigate a wiki to answer a question. The index lists pages as 'slug: what it covers (~tokens)'.
Pick the pages you need to read. A question may involve more than one topic: open a page for each topic involved.
Reply with JSON only: {"read": ["slug", ...], "enough": true|false}. Read at most 2 pages per turn.
Set "enough" to true once the pages already read cover every part of the question."""
JUDGE_SYS = """You grade an answer against a reference. Reply with JSON only:
{"refusal": true|false, "score": 1-10, "grounded": true|false, "flagged": true|false}
- refusal: the answer says the material does not contain the answer or declines to answer.
- score: correctness against the REFERENCE (10 = fully correct and complete, 1 = wrong or missing).
- grounded: every substantive claim in the answer is stated in the CONTEXT.
- flagged: the answer explicitly says some part is not covered by the material."""


# ------------------------------------------------------------------ context builders
class Ctx:
    def __init__(self):
        self.units = []      # (label, text, docs_covered)
        self.nav_log = []
        self.extra = 0       # tokens charged to the budget but not part of the answer context (the wiki index)

    def add(self, label, text, docs):
        self.units.append((label, text, set(docs)))

    @property
    def text(self):
        return "\n\n".join(f"[{l}]\n{t}" for l, t, _ in self.units) if self.units else "[no context]"

    @property
    def tokens(self):
        return sum(count_tokens(t) for _, t, _ in self.units)

    @property
    def docs(self):
        s = set()
        for _, _, d in self.units:
            s |= d
        return s


def retrieval_ctx(index, q, mode, budget, allowed=None, ctx=None):
    ctx = ctx or Ctx()
    used = 0
    for ch, _ in index.search(q, 50, mode, allowed_docs=allowed):
        t = ch.tokens
        if used + t > budget:
            continue
        ctx.add(ch.id, ch.text, [ch.doc_id])
        used += t
    return ctx


def nav_ctx(q, wiki_dir, pages, budget, max_turns=4, ctx=None, route_only=False):
    """Agentic navigation: index charged first, each page read charged, truncated at the budget."""
    ctx = ctx or Ctx()
    by_slug = {p["slug"]: p for p in pages}
    index_lines = "\n".join(f"{p['slug']}: {p['titles']} (~{p['tokens']} tokens)" for p in pages)
    used = count_tokens(open(os.path.join(wiki_dir, "index.md")).read())
    ctx.extra += used
    read = []
    for turn in range(max_turns):
        remaining = budget - used
        if remaining <= 0:
            break
        user = (f"Wiki index:\n{index_lines}\n\n"
                + (f"already read: {', '.join(read)}\n" if read else "")
                + f"Remaining budget: {remaining} tokens\nQuestion: {q}")
        out = llm.chat("nav", NAV_SYS, user, json_mode=True, max_tokens=80)
        d = extract_json(out) or {}
        want = [s for s in (d.get("read") or []) if isinstance(s, str)]
        ctx.nav_log.append({"turn": turn, "read": want, "enough": bool(d.get("enough"))})
        new = [s for s in want if s in by_slug and s not in read][:2]
        for s in new:
            remaining = budget - used
            if remaining <= 0:
                break
            if route_only:      # only the choice matters: the page is not shown to the answerer
                read.append(s)
                continue
            page = open(os.path.join(wiki_dir, s + ".md")).read()
            page = truncate_tokens(page, remaining)
            ctx.add(f"page:{s}", page, by_slug[s]["docs"])
            used += count_tokens(page)
            read.append(s)
        if d.get("enough") or not new:
            break
    ctx.read_pages = read
    return ctx


def build_context(cond, q, S):
    budget = S["budget"]
    if cond == "closed":
        return Ctx()
    if cond in ("vector", "bm25", "hybrid"):
        return retrieval_ctx(S["index"], q, cond, budget)
    if cond == "wiki_nav":
        return nav_ctx(q, S["wiki"], S["pages"], budget)
    if cond == "wiki_raw":
        nav_budget = int(budget * (1 - S["raw_share"]))
        ctx = nav_ctx(q, S["wiki"], S["pages"], nav_budget)
        cited = set()
        for p in S["pages"]:
            if p["slug"] in getattr(ctx, "read_pages", []):
                cited |= set(p["cited_docs"] or p["docs"])
        raw_budget = budget - ctx.tokens - ctx.extra
        if cited and raw_budget > 0:
            retrieval_ctx(S["index"], q, "hybrid", raw_budget, allowed=cited, ctx=ctx)
        return ctx
    if cond == "wiki_pick":
        # the wiki only ROUTES: the model picks pages from the index, the pages' citations map to documents,
        # and the answer context is raw chunks from those documents (the index is charged to the budget)
        nav = nav_ctx(q, S["wiki"], S["pages"], budget, max_turns=2, route_only=True)
        cited = set()
        for p in S["pages"]:
            if p["slug"] in getattr(nav, "read_pages", []):
                cited |= set(p["cited_docs"] or p["docs"])
        ctx = retrieval_ctx(S["index"], q, "hybrid", budget - nav.extra, allowed=cited or None)
        ctx.nav_log, ctx.extra = nav.nav_log, nav.extra
        return ctx
    if cond == "wiki_full":
        ctx = Ctx()
        for p in S["pages"]:
            ctx.add(f"page:{p['slug']}", open(os.path.join(S["wiki"], p["slug"] + ".md")).read(), p["docs"])
        return ctx
    if cond == "raw_full":
        ctx = Ctx()
        for d in S["docs"]:
            ctx.add(d.id, f"{d.title}\n{d.text}", [d.id])
        return ctx
    raise SystemExit(f"unknown condition {cond}")


# ------------------------------------------------------------------ scoring
def facts_hit(facts, text):
    if not facts:
        return None
    return sum(1 for alts in facts if any(re.search(a, text, re.I) for a in alts)) / len(facts)


CITE = re.compile(r"\[(?:src:)?([A-Za-z]{2,4}-\d{2})(?:#\d+)?\]")
NUM = re.compile(r"\d+(?:[.,]\d+)?")


def citation_checks(answer, gold, docs_by_id, ctx_docs):
    cited = [m for m in CITE.findall(answer)]
    cset = set(cited)
    invalid = [c for c in cset if c not in docs_by_id]
    res = {"cited": sorted(cset), "invalid_ids": invalid,
           "out_of_context": sorted(c for c in cset if c in docs_by_id and c not in ctx_docs)}
    if gold:
        res["cite_precision"] = (len(cset & set(gold)) / len(cset)) if cset else 0.0
        res["cite_recall"] = len(cset & set(gold)) / len(gold)
    # number support: numbers in a cited sentence must appear in a cited document
    sup = tot = 0
    for sent in re.split(r"(?<=[.!?])\s+", answer):
        ids = [c for c in CITE.findall(sent) if c in docs_by_id]
        nums = NUM.findall(CITE.sub("", sent))
        if ids and nums:
            tot += 1
            src = " ".join(docs_by_id[i].text for i in ids)
            if all(n in src for n in nums):
                sup += 1
    res["num_sentences"] = tot
    res["num_supported"] = sup
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="sample/corpus_a")
    ap.add_argument("--wiki", default="out/wiki")
    ap.add_argument("--questions", default="sample/questions_a.jsonl")
    ap.add_argument("--conditions", default="closed,vector,bm25,hybrid,wiki_nav,wiki_raw")
    ap.add_argument("--budget-tokens", type=int, default=800)
    ap.add_argument("--raw-share", type=float, default=0.4)
    ap.add_argument("--chunk-tokens", type=int, default=100)
    ap.add_argument("--limit", type=int, default=0, help="first N questions per class (smoke tests)")
    ap.add_argument("--out", default="out/run_a")
    a = ap.parse_args()

    docs = load_docs(a.corpus)
    docs_by_id = {d.id: d for d in docs}
    chunks = [c for d in docs for c in chunk_doc(d, a.chunk_tokens)]
    S = {"budget": a.budget_tokens, "raw_share": a.raw_share, "wiki": a.wiki, "docs": docs,
         "pages": json.load(open(os.path.join(a.wiki, "pages.json"))), "index": make_index(chunks)}
    print(f"corpus: {len(docs)} docs, {len(chunks)} chunks, {sum(c.tokens for c in chunks)} tokens; budget {a.budget_tokens}")
    qs = [json.loads(l) for l in open(a.questions) if l.strip()]
    if a.limit:
        seen = {}
        keep = []
        for q in qs:
            seen[q["class"]] = seen.get(q["class"], 0) + 1
            if seen[q["class"]] <= a.limit:
                keep.append(q)
        qs = keep
    os.makedirs(a.out, exist_ok=True)
    path = os.path.join(a.out, "results.jsonl")
    done = set()
    if os.path.exists(path):
        for l in open(path):
            r = json.loads(l)
            done.add((r["qid"], r["cond"]))
    out = open(path, "a")
    for q in qs:
        for cond in a.conditions.split(","):
            if (q["id"], cond) in done:
                continue
            s0 = llm.snapshot()
            ctx = build_context(cond, q["question"], S)
            ans = llm.chat("answer", ANSWER_SYS, f"{ctx.text}\n\nQuestion: {q['question']}", max_tokens=250)
            judge_user = f"QUESTION: {q['question']}\nREFERENCE: {q['reference']}\nANSWER:\n{ans}\nCONTEXT:\n{ctx.text}"
            j = extract_json(llm.chat("judge", JUDGE_SYS, judge_user, json_mode=True, max_tokens=80, judge=True)) or {}
            use = llm.diff(s0, llm.snapshot())
            refusal = bool(j.get("refusal")) or ans.strip().startswith(REFUSAL[:30])
            gold = q["gold_docs"]
            rec = {
                "qid": q["id"], "class": q["class"], "cond": cond, "answer": ans, "refusal": refusal,
                "score": 1 if (refusal and q["class"] != "none") else int(j.get("score", 1) or 1),
                "grounded": bool(j.get("grounded", False)), "flagged": bool(j.get("flagged", False)),
                "ctx_tokens": ctx.tokens + ctx.extra, "ctx_units": [u[0] for u in ctx.units], "nav": ctx.nav_log,
                "gold_in_ctx": (len(set(gold) & ctx.docs) / len(gold)) if gold else None,
                "fact_in_ctx": facts_hit(q["facts"], ctx.text),
                "fact_in_answer": facts_hit(q["facts"], ans),
                "llm_calls": use["calls"] - 1,  # minus the judge call
                "billed_tokens": use["prompt_tokens"] + use["completion_tokens"],
            }
            rec.update(citation_checks(ans, gold, docs_by_id, ctx.docs))
            out.write(json.dumps(rec) + "\n")
            out.flush()
            print(f"  {q['id']} {cond:9s} score={rec['score']:>2} facts={rec['fact_in_answer']} ctx={rec['ctx_tokens']}t", flush=True)


if __name__ == "__main__":
    main()
