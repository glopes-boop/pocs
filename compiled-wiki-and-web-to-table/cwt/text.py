"""Text utilities: front-matter docs, token counting, chunking, BM25, JSON extraction."""
import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional

WORD = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> List[str]:
    return WORD.findall(text.lower())


def count_tokens(text: str) -> int:
    """Cheap, dependency-free token estimate (words + punctuation).

    It is applied the same way to every condition, which is what matters for a matched budget.
    Set CWT_TIKTOKEN=1 to use tiktoken if it is installed.
    """
    if os.getenv("CWT_TIKTOKEN") == "1":
        try:
            import tiktoken  # type: ignore

            return len(tiktoken.get_encoding("cl100k_base").encode(text))
        except Exception:
            pass
    return len(re.findall(r"\w+|[^\w\s]", text))


def truncate_tokens(text: str, max_tokens: int) -> str:
    """Cut text to roughly max_tokens (same estimator as count_tokens)."""
    parts = re.findall(r"\s*\w+|\s*[^\w\s]", text)
    if len(parts) <= max_tokens:
        return text
    return "".join(parts[:max_tokens]) + " [...cut by budget]"


@dataclass
class Doc:
    id: str
    title: str
    text: str
    meta: Dict[str, str] = field(default_factory=dict)

    @property
    def topic(self) -> str:
        return self.meta.get("topic", "")


def parse_front_matter(raw: str):
    meta: Dict[str, str] = {}
    body = raw
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end > 0:
            for line in raw[3:end].strip().splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip()
            body = raw[end + 4:].lstrip("\n")
    return meta, body


def load_docs(folder: str) -> List[Doc]:
    docs = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            meta, body = parse_front_matter(fh.read())
        docs.append(Doc(id=meta.get("id", name[:-3]), title=meta.get("title", name[:-3]), text=body.strip(), meta=meta))
    return docs


@dataclass
class Chunk:
    id: str          # doc_id#n
    doc_id: str
    text: str
    meta: Dict[str, str] = field(default_factory=dict)

    @property
    def tokens(self) -> int:
        return count_tokens(self.text)


def chunk_doc(doc: Doc, max_tokens: int = 220) -> List[Chunk]:
    """Paragraph-packing chunker. Chunks never cross document boundaries."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", doc.text) if p.strip()]
    chunks: List[Chunk] = []
    cur: List[str] = []
    cur_t = 0
    for p in paras:
        t = count_tokens(p)
        if cur and cur_t + t > max_tokens:
            chunks.append(("\n\n".join(cur)))
            cur, cur_t = [], 0
        cur.append(p)
        cur_t += t
    if cur:
        chunks.append("\n\n".join(cur))
    return [Chunk(id=f"{doc.id}#{i + 1}", doc_id=doc.id, text=f"{doc.title}\n{c}", meta=doc.meta) for i, c in enumerate(chunks)]


class BM25:
    def __init__(self, texts: List[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(tokenize(t)) for t in texts]
        self.len = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        df: Counter = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query: str) -> List[float]:
        q = tokenize(query)
        out = []
        for d, ln in zip(self.docs, self.len):
            s = 0.0
            for t in q:
                f = d.get(t, 0)
                if f:
                    s += self.idf.get(t, 0.0) * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * ln / self.avg))
            out.append(s)
        return out


def extract_json(text: str):
    """Parse the first JSON object/array in a model reply (tolerates code fences and chatter)."""
    if text is None:
        return None
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        return json.loads(t)
    except Exception:
        pass
    for open_c, close_c in (("{", "}"), ("[", "]")):
        s = t.find(open_c)
        e = t.rfind(close_c)
        if s >= 0 and e > s:
            try:
                return json.loads(t[s:e + 1])
            except Exception:
                continue
    return None


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
