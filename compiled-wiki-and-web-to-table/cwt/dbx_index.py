"""Databricks Vector Search (AI Search) backend with the same interface as retrieval.Index.

NOT TESTED HERE (no workspace access). Method and argument names follow the databricks-vectorsearch
SDK as documented; confirm them in your workspace version before relying on this (step 2 of the runbook).
The index must be a Delta Sync index over cwt_chunks with primary key chunk_id and the columns
doc_id, topic (filters) and chunk_text (embedded). Chunk text for the context is taken from the local
corpus folder (same chunking as 01_load_corpus.py), so both sides must use the same --chunk-tokens.
"""
from typing import Iterable, List, Optional, Sequence, Tuple

from .text import Chunk


class DatabricksIndex:
    def __init__(self, chunks: Sequence[Chunk], spec: str):
        from databricks.vector_search.client import VectorSearchClient  # lazy: only on Databricks

        endpoint, name = spec.split("::")
        self.idx = VectorSearchClient(disable_notice=True).get_index(endpoint_name=endpoint, index_name=name)
        self.by_id = {c.id: c for c in chunks}

    def search(self, query: str, k: int, mode: str = "hybrid", allowed_docs: Optional[Iterable[str]] = None,
               exclude_docs: Optional[Iterable[str]] = None) -> List[Tuple[Chunk, float]]:
        filters = {}
        if allowed_docs is not None:
            filters["doc_id"] = list(allowed_docs)
        if exclude_docs:
            filters["doc_id NOT"] = list(exclude_docs)
        qt = {"hybrid": "HYBRID", "vector": "ANN", "bm25": "FULL_TEXT"}[mode]  # FULL_TEXT: confirm availability
        r = self.idx.similarity_search(query_text=query, columns=["chunk_id", "doc_id"], num_results=k,
                                       query_type=qt, filters=filters or None)
        rows = r["result"]["data_array"]
        return [(self.by_id[row[0]], float(row[-1])) for row in rows if row[0] in self.by_id]
