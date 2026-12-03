"""Chunk index with BM25, vector and hybrid (reciprocal rank fusion) search plus a doc-level filter.

The doc filter plays the role of the SQL WHERE clause (permissions, as_of, source restriction) that
the lakehouse applies before ranking.
"""
import os
from typing import Iterable, List, Optional, Sequence, Tuple

from .llm import embed_texts, cosine
from .text import BM25, Chunk


class Index:
    def __init__(self, chunks: Sequence[Chunk]):
        self.chunks = list(chunks)
        self.bm25 = BM25([c.text for c in self.chunks])
        self.vecs = embed_texts([c.text for c in self.chunks])

    def _rank(self, scores, allowed: Optional[set]):
        idx = [i for i in range(len(self.chunks)) if allowed is None or self.chunks[i].doc_id in allowed]
        idx.sort(key=lambda i: -scores[i])
        return idx

    def search(self, query: str, k: int, mode: str = "hybrid", allowed_docs: Optional[Iterable[str]] = None,
               exclude_docs: Optional[Iterable[str]] = None) -> List[Tuple[Chunk, float]]:
        allowed = set(allowed_docs) if allowed_docs is not None else None
        if exclude_docs:
            ex = set(exclude_docs)
            allowed = {c.doc_id for c in self.chunks if c.doc_id not in ex} if allowed is None else allowed - ex
        bm = self.bm25.scores(query)
        qv = embed_texts([query])[0]
        vs = [cosine(qv, v) for v in self.vecs]
        if mode == "bm25":
            order, sc = self._rank(bm, allowed), bm
        elif mode == "vector":
            order, sc = self._rank(vs, allowed), vs
        else:  # hybrid: reciprocal rank fusion, k=60
            rb = {i: r for r, i in enumerate(self._rank(bm, allowed))}
            rv = {i: r for r, i in enumerate(self._rank(vs, allowed))}
            sc = [0.0] * len(self.chunks)
            for i in rb:
                sc[i] = 1 / (60 + rb[i]) + 1 / (60 + rv[i])
            order = self._rank(sc, allowed)
        return [(self.chunks[i], sc[i]) for i in order[:k]]


def make_index(chunks: Sequence[Chunk]):
    """Local index by default. Set CWT_VS_INDEX='<endpoint>::<catalog.schema.index>' to search a Databricks
    Vector Search (AI Search) index instead (see databricks/README section in the main README)."""
    spec = os.getenv("CWT_VS_INDEX")
    if spec:
        from .dbx_index import DatabricksIndex
        return DatabricksIndex(chunks, spec)
    return Index(chunks)
