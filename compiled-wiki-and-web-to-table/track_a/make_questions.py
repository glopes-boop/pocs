#!/usr/bin/env python3
"""Draft an evaluation set from YOUR corpus with an LLM; a domain expert must review every line.

  python track_a/make_questions.py --corpus <folder> --single 30 --cross 30 --none 8 --out my_questions.jsonl

single: one document -> question + reference + key facts
cross:  two documents of DIFFERENT topics -> question that needs both
none:   plausible in-scope question that the corpus does not answer (you must verify that no document does)
The sample set in sample/questions_a.jsonl was written by hand; generated sets are drafts, not ground truth.
"""
import argparse
import json
import os
import random
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cwt import llm  # noqa: E402
from cwt.text import extract_json, load_docs  # noqa: E402

SYS = """You write evaluation questions for a knowledge base. Reply with JSON only:
{"question": "...", "reference": "answer in at most 40 words, only from the documents", "facts": ["short exact strings (numbers, names) that a correct answer must contain"]}
The question must be self-contained (no 'the document'), specific, and answerable only with the documents given.
For two documents, the question must need a fact from EACH document."""
NONE_SYS = """Write ONE plausible question about the same domain that the documents below do NOT answer (a different system, vendor or number they never mention). Reply with JSON only: {"question": "..."}"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", required=True)
    ap.add_argument("--single", type=int, default=10)
    ap.add_argument("--cross", type=int, default=10)
    ap.add_argument("--none", type=int, default=3)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default="questions_draft.jsonl")
    a = ap.parse_args()
    rnd = random.Random(a.seed)
    docs = load_docs(a.corpus)
    rows = []

    def add(cls, picked, n):
        d = extract_json(llm.chat("gen_question", SYS, "\n\n".join(f"[{x.id}] {x.title}\n{x.text}" for x in picked), json_mode=True, max_tokens=300))
        if not isinstance(d, dict) or "question" not in d:
            return
        rows.append({"id": f"{cls[0]}{n:02d}", "class": cls, "question": d["question"], "gold_docs": [x.id for x in picked],
                     "facts": [[re.escape(f)] for f in d.get("facts", []) if isinstance(f, str)], "reference": d.get("reference", "")})

    for i in range(a.single):
        add("single", [rnd.choice(docs)], i + 1)
    for i in range(a.cross):
        for _ in range(20):
            x, y = rnd.sample(docs, 2)
            if x.topic != y.topic:
                add("cross", [x, y], i + 1)
                break
    for i in range(a.none):
        d = extract_json(llm.chat("gen_none", NONE_SYS, "\n\n".join(f"{x.title}" for x in rnd.sample(docs, min(6, len(docs)))), json_mode=True, max_tokens=100))
        if isinstance(d, dict) and "question" in d:
            rows.append({"id": f"n{i + 1:02d}", "class": "none", "question": d["question"], "gold_docs": [], "facts": [],
                         "reference": "The material does not cover this."})
    with open(a.out, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    print(f"{len(rows)} draft questions -> {a.out} (review them!)")


if __name__ == "__main__":
    main()
