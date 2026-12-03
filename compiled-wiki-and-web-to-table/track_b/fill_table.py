#!/usr/bin/env python3
"""Track B: fill a typed table from documents, with per-cell provenance, using three retrieval strategies.

  P1 value-wise  one search per cell (template query), entity matching, evidence-only extraction, fusion
  P2 record-wise one search per entity (all attributes at once), same extraction and fusion
  P3 adaptive    P2 first, then extra searches only for attributes whose evidence is still insufficient;
                 rules decide when to search and stop, the LLM only writes the targeted query

All three share matching, extraction and DETERMINISTIC fusion (code, not LLM), so the difference between
them is the retrieval strategy. Design follows arXiv 2612.03623 (Web-to-Table), adapted to a document index.

  python track_b/fill_table.py --corpus sample/corpus_b --schema sample/schema_b.json \
      --pipelines p1,p2,p3 --out out/run_b [--entities a,b] [--match rule|llm] [--k 4]
"""
import argparse
import csv
import json
import os
import re
import statistics
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cwt import llm  # noqa: E402
from cwt.retrieval import make_index  # noqa: E402
from cwt.text import chunk_doc, extract_json, load_docs  # noqa: E402

MATCH_SYS = """You decide which sources are about the target entity. For each numbered source answer with a label:
- match: the source is about the target entity
- conflict: the source clearly describes a DIFFERENT entity (a namesake, an older or retired version, a sibling)
- no_signal: the source does not mention the entity
MODE is 'entity-only' (judge only whether the source is about the target) or 'query-aware' (a source about another entity is still a 'match' when it is needed to answer the QUERY, for example the upstream dataset).
Reply with JSON only: {"labels":[{"i":1,"label":"match","confidence":0.9}, ...]}"""

EXTRACT_SYS = """You extract values for a table from numbered sources. Reply with JSON only:
{"candidates":[{"attribute":"<name>","value":"<value>","source":<source number>,"derived":false,"rationale":"<short quote or reasoning>"}]}
Rules:
1. Extract only what answers the attribute's definition for the TARGET entity.
2. Normalize the value to the attribute's type and format (units, spelling, date format). A refresh phrase like 'four times a day' becomes hours.
3. Use evidence only: never world knowledge or guesses. If no source states it, return no candidate for that attribute.
4. Derive a value only when every needed fact is stated in the sources and the computation is deterministic (a comparison or arithmetic); set "derived": true.
5. TEMPLATE_RULE
One candidate per source per attribute. Cite only the source number."""
RECORD_RULE = "Record template: extract all requested attributes; derive a value only from facts stated in ONE source."
CELL_RULE = "Cell template: one attribute; facts may come from different sources if they share the same basis (same definition and a comparable date)."

QUERY_SYS = """You write ONE search query to find evidence for a table cell. Reply with JSON only: {"query": "..."}.
Constraints: do not repeat an earlier query; do not state facts you merely believe; do not name a file or website.
If the attribute needs facts about a SECOND entity (a comparison with the upstream dataset, for example), write one query that names every sub-fact so one search can surface them together.
Otherwise look up the fact from a new angle (other wording, another document type such as runbook, catalog entry, release notes, ticket)."""


# ---------------------------------------------------------------- environment
class Env:
    def __init__(self, a):
        self.docs = load_docs(a.corpus)
        self.doc = {d.id: d for d in self.docs}
        chunks = [c for d in self.docs for c in chunk_doc(d, 250)]
        self.index = make_index(chunks)
        self.chunk_by_id = {c.id: c for c in chunks}
        sch = json.load(open(a.schema))
        self.etype, self.as_of, self.attrs = sch["entity_type"], sch["as_of"], sch["attributes"]
        self.attr = {x["name"]: x for x in self.attrs}
        ents = [l.strip() for l in open(os.path.join(os.path.dirname(a.schema), "entities_b.txt")) if l.strip()] if not a.entities else a.entities.split(",")
        self.entities = ents
        self.k, self.match_mode, self.a = a.k, a.match, a
        self.known_names = set(re.findall(r"`([a-z0-9_]+)`", " ".join(d.text for d in self.docs))) | set(ents)
        self.cache = {}  # retrieval cache shared by pipelines (repeatability); searches are still counted per pipeline


class Counter2:
    def __init__(self):
        self.searches = 0
        self.queries = []


def search(env, ctr, query, exclude=()):
    ctr.searches += 1
    ctr.queries.append(query)
    key = (query, tuple(sorted(exclude)))
    if key not in env.cache:
        env.cache[key] = env.index.search(query, env.k, "hybrid", exclude_docs=exclude or None)
    srcs = []
    for i, (ch, _) in enumerate(env.cache[key], 1):
        d = env.doc[ch.doc_id]
        srcs.append({"i": i, "doc": d.id, "text": ch.text, "date": d.meta.get("date", ""),
                     "authority": float(d.meta.get("authority", 0.5))})
    return srcs


# ---------------------------------------------------------------- shared stages
def entity_match(env, entity, query, srcs, mode):
    if not srcs:
        return []
    if env.match_mode == "rule":
        if mode == "query-aware":
            return srcs
        keep = []
        me = {entity, entity.replace("_", " ")}
        for s in srcs:
            t = s["text"].lower()
            mentions_me = any(re.search(rf"(?<![a-z0-9_]){re.escape(m)}(?![a-z0-9_])", t) for m in me)
            others = [n for n in env.known_names if n != entity and re.search(rf"`{re.escape(n)}`", t)]
            if mentions_me or not others:
                keep.append(s)
        return keep
    body = "\n".join(f"[S{s['i']}] {s['text']}" for s in srcs)
    user = f"ENTITY: {entity}\nTYPE: {env.etype}\nMODE: {mode}\nQUERY: {query}\nSOURCES:\n{body}"
    d = extract_json(llm.chat("match", MATCH_SYS, user, json_mode=True, max_tokens=200)) or {}
    drop = {int(x["i"]) for x in d.get("labels", []) if isinstance(x, dict) and x.get("label") == "conflict"
            and float(x.get("confidence", 0) or 0) >= env.a.tau and str(x.get("i", "")).isdigit()}
    return [s for s in srcs if s["i"] not in drop]


def extract(env, entity, attrs, srcs, template):
    if not srcs or not attrs:
        return []
    adesc = [{"name": a["name"], "type": a["type"], "format": a["format"], "description": a["description"],
              "hints": a["keywords"]} for a in attrs]
    body = "\n".join(f"[S{s['i']}] (document date {s['date']}) {s['text']}" for s in srcs)
    user = f"ENTITY: {entity}\nTYPE: {env.etype}\nATTRIBUTES: {json.dumps(adesc)}\nSOURCES:\n{body}"
    sysm = EXTRACT_SYS.replace("TEMPLATE_RULE", RECORD_RULE if template == "record" else CELL_RULE)
    d = extract_json(llm.chat("extract", sysm, user, json_mode=True, max_tokens=500)) or {}
    by_i = {s["i"]: s for s in srcs}
    names = {a["name"] for a in attrs}
    out = []
    for c in d.get("candidates", []) if isinstance(d, dict) else []:
        try:
            i = int(c.get("source"))
        except Exception:
            continue
        if c.get("attribute") in names and i in by_i and c.get("value") not in (None, "", "null"):
            s = by_i[i]
            out.append({"entity": entity, "attribute": c["attribute"], "raw": str(c["value"]), "doc": s["doc"],
                        "authority": s["authority"], "date": s["date"], "derived": bool(c.get("derived")),
                        "rationale": str(c.get("rationale", ""))[:160]})
    return out


def normalize(attr, raw):
    t = attr["type"]
    v = str(raw).strip().strip("`'\"")
    if t == "numeric":
        m = re.search(r"-?\d+(?:[.,]\d+)?", v.replace(",", "") if re.search(r"\d,\d{3}", v) else v.replace(",", "."))
        return round(float(m.group(0)), 4) if m else None
    if t == "boolean":
        lv = v.lower()
        return "true" if lv in ("true", "yes", "1") else "false" if lv in ("false", "no", "0") else None
    if t == "date":
        m = re.search(r"\d{4}-\d{2}-\d{2}", v)
        return m.group(0) if m else None
    lv = re.sub(r"\s+team$", "", v, flags=re.I).strip().lower()
    if attr["name"] == "schema_version":
        m = re.search(r"v\d+\.\d+", lv)
        return m.group(0) if m else None
    return lv or None


def fuse(env, entity, attr, cands):
    """Deterministic resolver (voting / most recent), ties broken by authority then date. Returns cell dict."""
    good = []
    for c in cands:
        n = normalize(attr, c["raw"])
        if n is not None:
            good.append(dict(c, norm=n))
    if not good:
        return {"value": None, "status": "empty", "sources": [], "confidence": "none", "candidates": len(cands), "rationale": ""}
    if attr["resolver"] == "most_recent":
        win = max(good, key=lambda c: (c["date"], c["authority"]))
        value = win["norm"]
    else:
        votes = defaultdict(set)
        for c in good:
            votes[c["norm"]].add(c["doc"])
        value = max(votes, key=lambda v: (len(votes[v]), max(c["authority"] for c in good if c["norm"] == v),
                                         max(c["date"] for c in good if c["norm"] == v)))
    sup = [c for c in good if c["norm"] == value]
    docs = sorted({c["doc"] for c in sup})
    conf = "high" if len(docs) >= 2 else ("medium" if sufficient(env, good) else "low")
    return {"value": value, "status": "filled", "sources": docs, "confidence": conf, "candidates": len(good),
            "rationale": sup[0]["rationale"], "derived": any(c["derived"] for c in sup)}


def sufficient(env, cands, ts=False):
    """P3 sufficiency (paper): >=3 candidates, or a well-linked source (authority >= 0.5), or a recent one for
    time-sensitive attributes. With --ts-guard a time-sensitive attribute also needs 2 distinct documents."""
    if not cands:
        return False
    if ts and env.a.ts_guard and len({c["doc"] for c in cands}) < 2:
        return False
    recent_year = int(env.as_of[:4]) - 1
    return (len(cands) >= 3 or max(c["authority"] for c in cands) >= 0.5
            or (ts and max(int(c["date"][:4] or 0) for c in cands) >= recent_year))


def fmt_value(attr, v):
    if v is None:
        return ""
    if attr["type"] == "numeric":
        return str(int(v)) if float(v) == int(v) else str(v)
    return str(v)


# ---------------------------------------------------------------- pipelines
def cell_query(env, entity, attr):
    return f"{attr['description']} Dataset {entity}, as of {env.as_of}."


def entity_query(env, entity, attrs):
    return f"Provide the following information about the {env.etype} {entity} as of {env.as_of}: " + "; ".join(
        f"{a['name'].replace('_', ' ')} ({a['description']})" for a in attrs)


def run_p1(env, entity, ctr):
    cands = defaultdict(list)
    for attr in env.attrs:
        q = cell_query(env, entity, attr)
        srcs = entity_match(env, entity, q, search(env, ctr, q), "query-aware")
        cands[attr["name"]] += extract(env, entity, [attr], srcs, "cell")
    return cands, {}


def run_p2(env, entity, ctr):
    q = entity_query(env, entity, env.attrs)
    srcs = entity_match(env, entity, q, search(env, ctr, q), "entity-only")
    cands = defaultdict(list)
    for c in extract(env, entity, env.attrs, srcs, "record"):
        cands[c["attribute"]].append(c)
    return cands, {}


def run_p3(env, entity, ctr):
    a = env.a
    cands = defaultdict(list)
    ent_cov = Counter()   # entity-level queries that covered the attribute
    cell_cov = Counter()  # cell-level queries that covered the attribute
    cell_queries = defaultdict(list)
    log = []

    def tag(attr):
        n = attr["name"]
        if sufficient(env, cands[n], attr["time_sensitive"]):
            return "S"
        if ent_cov[n] < a.qe:
            return "E"
        if cell_cov[n] < a.qc:
            return "C"
        return "X"

    while ctr.searches < a.budget:
        tags = {x["name"]: tag(x) for x in env.attrs}
        if all(t in ("S", "X") for t in tags.values()):
            break
        ent_attrs = [x for x in env.attrs if tags[x["name"]] == "E"]
        if ent_attrs:  # entity turn: P2's sequence for the attributes still entity-level
            exclude = set()
            if any(ent_cov[x["name"]] for x in ent_attrs):  # a second entity turn broadens the pool
                exclude = {c["doc"] for x in ent_attrs for c in cands[x["name"]]}
            q = entity_query(env, entity, ent_attrs)
            srcs = entity_match(env, entity, q, search(env, ctr, q, exclude), "entity-only")
            for c in extract(env, entity, ent_attrs, srcs, "record"):
                cands[c["attribute"]].append(c)
            for x in ent_attrs:
                ent_cov[x["name"]] += 1
            log.append({"turn": "entity", "attrs": [x["name"] for x in ent_attrs], "exclude": sorted(exclude)})
            continue
        cell_attrs = [x for x in env.attrs if tags[x["name"]] == "C"]
        cell_attrs.sort(key=lambda x: (len(cands[x["name"]]) > 0))  # no candidates first
        attr = cell_attrs[0]
        tried = cell_queries[attr["name"]]
        user = (f"ENTITY: {entity}\nTYPE: {env.etype}\nATTRIBUTE: {attr['name']} - {attr['description']} ({attr['format']})\n"
                f"AS OF: {env.as_of}\n" + "".join(f"TRIED: {t}\n" for t in tried))
        d = extract_json(llm.chat("query", QUERY_SYS, user, json_mode=True, max_tokens=120)) or {}
        q = str(d.get("query") or cell_query(env, entity, attr))
        if q in tried:
            q = cell_query(env, entity, attr) + f" ({len(tried) + 1})"
        tried.append(q)
        srcs = entity_match(env, entity, q, search(env, ctr, q), "query-aware")
        cands[attr["name"]] += extract(env, entity, [attr], srcs, "cell")
        cell_cov[attr["name"]] += 1
        log.append({"turn": "cell", "attr": attr["name"], "query": q})
    return cands, {"turns": log, "tags": {x["name"]: tag(x) for x in env.attrs}}


PIPES = {"p1": run_p1, "p2": run_p2, "p3": run_p3}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="sample/corpus_b")
    ap.add_argument("--schema", default="sample/schema_b.json")
    ap.add_argument("--pipelines", default="p1,p2,p3")
    ap.add_argument("--entities", default="", help="comma list (default: all in entities_b.txt)")
    ap.add_argument("--out", default="out/run_b")
    ap.add_argument("--k", type=int, default=4, help="results per search")
    ap.add_argument("--match", choices=["llm", "rule"], default="llm")
    ap.add_argument("--tau", type=float, default=0.6, help="min confidence to drop a conflicting source")
    ap.add_argument("--budget", type=int, default=6, help="P3: max searches per entity")
    ap.add_argument("--qe", type=int, default=2, help="P3: max entity-level queries per attribute")
    ap.add_argument("--qc", type=int, default=2, help="P3: max cell-level queries per attribute")
    ap.add_argument("--ts-guard", action="store_true", help="P3: time-sensitive attributes need 2 distinct documents to count as sufficient")
    a = ap.parse_args()
    env = Env(a)
    print(f"{len(env.docs)} docs, {len(env.entities)} entities x {len(env.attrs)} attributes, k={a.k}, match={a.match}")
    for pname in a.pipelines.split(","):
        odir = os.path.join(a.out, pname)
        os.makedirs(odir, exist_ok=True)
        rows, traces = [], []
        searches = 0
        s0, t0 = llm.snapshot(), time.time()
        per_entity_searches = []
        for ent in env.entities:
            ctr = Counter2()
            cands, extra = PIPES[pname](env, ent, ctr)
            searches += ctr.searches
            per_entity_searches.append(ctr.searches)
            for attr in env.attrs:
                cell = fuse(env, ent, attr, cands.get(attr["name"], []))
                if pname == "p3":
                    cell["sufficient_tag"] = extra["tags"][attr["name"]]
                rows.append({"entity": ent, "attribute": attr["name"], "value": fmt_value(attr, cell["value"]),
                             "confidence": cell["confidence"], "sources": "|".join(cell["sources"]),
                             "derived": int(bool(cell.get("derived")))})
                traces.append({"pipeline": pname, "entity": ent, "attribute": attr["name"], **cell})
            print(f"  {pname} {ent}: {ctr.searches} searches", flush=True)
        use = llm.diff(s0, llm.snapshot())
        stats = {"pipeline": pname, "entities": len(env.entities), "cells": len(rows), "searches": searches,
                 "llm_calls": use["calls"], "prompt_tokens": use["prompt_tokens"], "completion_tokens": use["completion_tokens"],
                 "seconds": round(time.time() - t0, 1)}
        with open(os.path.join(odir, "table.csv"), "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["entity", "attribute", "value", "confidence", "sources", "derived"])
            w.writeheader()
            w.writerows(rows)
        with open(os.path.join(odir, "trace.jsonl"), "w") as fh:
            for t in traces:
                fh.write(json.dumps(t) + "\n")
        json.dump(stats, open(os.path.join(odir, "stats.json"), "w"), indent=1)
        print(json.dumps(stats))


if __name__ == "__main__":
    main()
