"""Deterministic offline stand-in for the LLM, used only to smoke-test the plumbing (CI-style).

It reads the same prompts as the real model and answers with simple rules. Numbers produced with it say
nothing about wiki vs RAG or about table-filling pipelines.
"""
import json
import re

from .text import tokenize, extract_json


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", t) if len(s.strip()) > 20]


def respond(task: str, system: str, user: str) -> str:
    fn = globals().get("_" + task)
    if fn is None:
        return "{}"
    return fn(system, user)


# ----------------------------------------------------------------- track A
def _compile_page(system, user):
    topic = re.search(r"Topic: (.*)", user).group(1)
    docs = re.findall(r"--- id: (\S+) \| title: .*?\n(.*?)(?=\n--- id:|\n\nOther pages)", user, flags=re.S)
    others = re.findall(r"^- ([a-z0-9\-]+):", user, flags=re.M)
    out = [f"# {topic.title()}", "", "## Facts"]
    for did, body in docs:
        for s in _sentences(body)[:5]:
            out.append(f"- {s} [src:{did}]")
    if others:
        out.append("Related: " + " ".join(f"[[{o}]]" for o in others[:2]))
    return "\n".join(out)


def _compile_doc(system, user):
    body = user.split("\n\n", 1)[1]
    return "\n".join("- " + x for x in _sentences(body)[:6])


def _related(system, user):
    slugs = re.findall(r"^- ([a-z0-9\-]+):", user.split("Other pages:")[1], flags=re.M)
    return json.dumps({"related": slugs[:2]})


def _nav(system, user):
    q = re.search(r"Question: (.*)", user).group(1)
    read = set(re.findall(r"already read: (.*)", user)[0].split(", ")) if "already read:" in user else set()
    cand = re.findall(r"^([a-z0-9\-]+): (.*)$", user.split("Wiki index:")[1].split("Question:")[0], flags=re.M)
    qt = set(tokenize(q))
    scored = sorted(((len(qt & set(tokenize(t + " " + s))), s) for s, t in cand), reverse=True)
    pick = [s for sc, s in scored if sc > 0 and s not in read][:1]
    return json.dumps({"read": pick, "enough": not pick})


def _answer(system, user):
    q = re.search(r"Question: (.*)", user).group(1)
    ctx = user.split("Question:")[0]
    if "[no context]" in ctx:
        return "I do not know."
    qt = set(tokenize(q))
    best = []
    cur = None
    for line in ctx.splitlines():
        m = re.match(r"^\[([A-Za-z0-9_\-#]+)\]", line)
        if m:
            cur = m.group(1)
        for s in _sentences(line):
            sc = len(qt & set(tokenize(s)))
            if sc >= 2 and cur:
                best.append((sc, s, cur))
    best.sort(key=lambda x: -x[0])
    if not best:
        return "The material does not cover this question."
    return " ".join(f"{s} [{c.split('#')[0]}]" for _, s, c in best[:3])


def _judge(system, user):
    ref = re.search(r"REFERENCE: (.*)", user).group(1)
    ans = user.split("ANSWER:")[1].split("CONTEXT:")[0]
    rt, at = set(tokenize(ref)), set(tokenize(ans))
    refusal = bool(re.search(r"does not cover|do not know|not covered|no information", ans, re.I))
    score = 1 + round(9 * len(rt & at) / max(1, len(rt)))
    return json.dumps({"refusal": refusal, "score": min(10, score), "grounded": True, "flagged": False})


# ----------------------------------------------------------------- track B
def _match(system, user):
    ent = re.search(r"ENTITY: (\S+)", user).group(1)
    n = len(re.findall(r"^\[S(\d+)\]", user, flags=re.M))
    labels = []
    for i in range(1, n + 1):
        seg = re.search(rf"\[S{i}\](.*?)(?=\n\[S\d+\]|\Z)", user, flags=re.S).group(1)
        labels.append({"i": i, "label": "match" if ent in seg else "no_signal", "confidence": 0.9})
    return json.dumps({"labels": labels})


def _extract(system, user):
    ent = re.search(r"ENTITY: (\S+)", user).group(1)
    attrs = json.loads(re.search(r"ATTRIBUTES: (\[.*\])", user).group(1))
    srcs = re.findall(r"\[S(\d+)\]\s*(.*?)(?=\n\[S\d+\]|\nRules|\Z)", user.split("SOURCES:")[1], flags=re.S)
    out = []
    for i, body in srcs:
        if ent not in body:
            continue
        for at in attrs:
            kws = [k.lower() for k in (at.get("hints") or at.get("keywords") or [])]
            for s in _sentences(body):
                if any(k in s.lower() for k in kws):
                    typ = at["type"]
                    if typ == "numeric":
                        m = re.search(r"\b(\d+(?:\.\d+)?)\b", s)
                        v = m.group(1) if m else None
                    elif typ == "boolean":
                        v = "false" if re.search(r"\bno\b|not|without", s, re.I) else "true"
                    elif typ == "date":
                        m = re.search(r"\d{4}-\d{2}-\d{2}", s)
                        v = m.group(0) if m else None
                    else:
                        m = re.search(r"\b(v\d+\.\d+|[a-z]+_[a-z_]+)\b|((?:[A-Z][A-Za-z]+ )+)team", s)
                        v = (m.group(1) or m.group(2).strip()) if m else None
                    if v:
                        out.append({"attribute": at["name"], "value": v, "source": int(i), "derived": False, "rationale": s[:80]})
                        break
    return json.dumps({"candidates": out})


def _query(system, user):
    ent = re.search(r"ENTITY: (\S+)", user).group(1)
    attr = re.search(r"ATTRIBUTE: (.*)", user).group(1)
    tried = user.count("TRIED:")
    return json.dumps({"query": f"{attr} of {ent} (alternative wording {tried + 1})"})
