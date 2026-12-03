#!/usr/bin/env python3
"""Track A, step 1: compile a corpus into a wiki (one concept page per topic, cross-links, inline citations).

  python track_a/compile_wiki.py --corpus sample/corpus_a --out out/wiki

Each page: facts as short bullets, every bullet ends with [src:doc_id], a Related line links other pages
with [[slug]]. The script lints the result (broken links, invalid citations, uncited bullets) and writes
index.md (one terse line per page) that the navigator reads first.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from cwt import llm  # noqa: E402
from cwt.text import count_tokens, extract_json, load_docs, slugify  # noqa: E402

SYSTEM = """You compile source documents into ONE wiki page for a knowledge base.
Rules:
- Use only the documents provided. Do not add outside knowledge.
- Keep every concrete number, threshold, duration, name, tool name and rule. Do not generalize them away.
- Write a title line '# <Topic>' and then short bullets grouped under '## ' headings.
- End EVERY bullet with the id of the document it came from, written exactly like [src:doc_id].
- Finish with one line 'Related: ' followed by links like [[slug]] to OTHER pages (only slugs from the list given) whose content this page depends on. Use [[...]] only for slugs in the list.
- At most {max_words} words. Output markdown only, no commentary."""


DOC_SYS = """Rewrite the document as 2 to 4 short factual bullets for a wiki page (each bullet at most 25 words).
Rules: use only the document; keep EVERY number, threshold, duration, name, tool name and rule exactly as written; one fact per bullet; no introduction, no commentary. Output only the bullets, each starting with '- '."""
REL_SYS = """You link wiki pages. Given a page and a list of other pages (slug: what it covers), choose up to 3 other pages whose content this page's facts depend on or are often needed together with.
Reply with JSON only: {"related": ["slug", ...]}. Use only slugs from the list."""


def build_user(topic, docs, others):
    parts = [f"Topic: {topic}", "", "Documents:"]
    for d in docs:
        parts.append(f"--- id: {d.id} | title: {d.title}\n{d.text}")
    parts.append("")
    parts.append("Other pages you may link to (slug: what it covers):")
    for slug, titles in others:
        parts.append(f"- {slug}: {titles}")
    return "\n".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--corpus", default="sample/corpus_a")
    ap.add_argument("--out", default="out/wiki")
    ap.add_argument("--max-words", type=int, default=230)
    ap.add_argument("--mode", choices=["sections", "topic"], default="sections",
                    help="sections: one small call per document + one call for Related links (robust with small models); "
                         "topic: one call per topic page (fewer calls, needs a stronger model)")
    ap.add_argument("--topics", default="", help="comma list to compile only some topics (smoke tests)")
    a = ap.parse_args()

    docs = load_docs(a.corpus)
    ids = {d.id for d in docs}
    topics = {}
    for d in docs:
        topics.setdefault(d.topic or "general", []).append(d)
    if a.topics:
        topics = {t: v for t, v in topics.items() if t in a.topics.split(",")}
    slugs = {t: slugify(t) for t in topics}
    os.makedirs(a.out, exist_ok=True)

    lint = {"pages": 0, "citations": 0, "invalid_citations": 0, "links": 0, "broken_links": 0,
            "bullets": 0, "uncited_bullets": 0, "number_checked_bullets": 0, "unsupported_number_bullets": 0}
    doc_text = {d.id: d.text for d in docs}
    pages = []
    snap0 = llm.snapshot()
    for topic, tdocs in topics.items():
        others = [(slugs[t], "; ".join(d.title for d in v)) for t, v in topics.items() if t != topic]
        if a.mode == "topic":
            raw = llm.chat("compile_page", SYSTEM.format(max_words=a.max_words), build_user(topic, tdocs, others),
                           max_tokens=900)
        else:
            parts = [f"# {topic.title()}", ""]
            for d in tdocs:
                bl = llm.chat("compile_doc", DOC_SYS, f"id: {d.id}\ntitle: {d.title}\n\n{d.text}", max_tokens=400)
                bullets = [re.sub(r"^[-*\u2022]\s*", "", l).strip() for l in bl.splitlines() if l.strip() and not l.strip().startswith("#")]
                parts.append(f"## {d.title}")
                for b in bullets:
                    b = re.sub(r"\s*\[(?:src:\s*)?[^\]]*\]\s*$", "", b)       # drop any citation the model wrote
                    parts.append(f"- {b} [src:{d.id}]")                          # the citation is added by construction
                parts.append("")
            cand = "\n".join(f"- {sl}: {ti}" for sl, ti in others)
            rj = extract_json(llm.chat("related", REL_SYS, "Page:\n" + "\n".join(parts) + f"\n\nOther pages:\n{cand}",
                                       json_mode=True, max_tokens=60)) or {}
            proposed = [slugify(x) for x in (rj.get("related") or []) if isinstance(x, str)][:3]
            rel = [x for x in proposed if x in slugs.values() and x != slugs[topic]]
            lint["links_dropped"] = lint.get("links_dropped", 0) + len(proposed) - len(rel)  # model proposals dropped before writing
            lint["links_proposed"] = lint.get("links_proposed", 0) + len(proposed)
            if rel:
                parts.append("Related: " + " ".join(f"[[{x}]]" for x in rel))
            raw = "\n".join(parts)
        # --- lint + repair (small models often write [doc_id] instead of [src:doc_id]: normalize)
        for did in ids:
            raw = re.sub(rf"\[(?:src:\s*)?{re.escape(did)}\]", f"[src:{did}]", raw)
        def fix_cite(m):
            lint["citations"] += 1
            if m.group(1) in ids:
                return m.group(0)
            lint["invalid_citations"] += 1
            return ""
        txt = re.sub(r"\[src:([A-Za-z0-9_\-]+)\]", fix_cite, raw)

        def fix_link(m):
            lint["links"] += 1
            if m.group(1) in slugs.values() and m.group(1) != slugs[topic]:
                return m.group(0)
            lint["broken_links"] += 1
            return m.group(1)
        txt = re.sub(r"\[\[([^\]]+)\]\]", fix_link, txt)
        for line in txt.splitlines():
            if line.strip().startswith(("-", "*")):
                lint["bullets"] += 1
                if "[src:" not in line:
                    lint["uncited_bullets"] += 1
                else:
                    # faithfulness check: every number in the bullet must appear in a cited document
                    cites = re.findall(r"\[src:([A-Za-z0-9_\-]+)\]", line)
                    nums = re.findall(r"\d+(?:[.,]\d+)?", re.sub(r"\[src:[^\]]+\]", "", line))
                    if nums and cites:
                        lint["number_checked_bullets"] += 1
                        src = " ".join(doc_text.get(c, "") for c in cites)
                        if not all(n in src for n in nums):
                            lint["unsupported_number_bullets"] += 1
        slug = slugs[topic]
        cited = sorted(set(re.findall(r"\[src:([A-Za-z0-9_\-]+)\]", txt)))
        page = txt.strip() + "\n"
        with open(os.path.join(a.out, slug + ".md"), "w") as fh:
            fh.write(page)
        src_nums = set(re.findall(r"\d+(?:[.,]\d+)?", " ".join(d.text for d in tdocs)))
        lint["source_numbers"] = lint.get("source_numbers", 0) + len(src_nums)
        lint["source_numbers_in_page"] = lint.get("source_numbers_in_page", 0) + sum(1 for n in src_nums if n in page)
        pages.append({"slug": slug, "topic": topic, "docs": [d.id for d in tdocs], "cited_docs": cited,
                      "tokens": count_tokens(page), "titles": "; ".join(d.title for d in tdocs)})
        lint["pages"] += 1
        print(f"  page {slug}: {count_tokens(page)} tokens, cites {len(cited)} docs", flush=True)

    index = "\n".join(f"{p['slug']}: {p['titles']}" for p in pages) + "\n"
    with open(os.path.join(a.out, "index.md"), "w") as fh:
        fh.write(index)
    use = llm.diff(snap0, llm.snapshot())
    lint.update({"index_tokens": count_tokens(index), "llm_calls": use["calls"],
                 "prompt_tokens": use["prompt_tokens"], "completion_tokens": use["completion_tokens"],
                 "uncited_bullet_rate": round(lint["uncited_bullets"] / max(1, lint["bullets"]), 3),
                 "invalid_citation_rate": round(lint["invalid_citations"] / max(1, lint["citations"]), 3),
                 "number_recall": round(lint.get("source_numbers_in_page", 0) / max(1, lint.get("source_numbers", 1)), 3),
                 "unsupported_number_rate": round(lint["unsupported_number_bullets"] / max(1, lint["number_checked_bullets"]), 3)})
    json.dump(pages, open(os.path.join(a.out, "pages.json"), "w"), indent=1)
    json.dump(lint, open(os.path.join(a.out, "lint.json"), "w"), indent=1)
    print(json.dumps(lint))


if __name__ == "__main__":
    main()
