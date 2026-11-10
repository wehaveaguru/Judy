from config import DENSE_K, BM25_K, FINAL_K, RRF_K


def rrf(ranked_lists: list[list[str]], k: int = RRF_K, top_n: int = FINAL_K) -> list[str]:
    """Reciprocal Rank Fusion: score = sum of 1 / (k + rank) across lists."""
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, chunk_id in enumerate(ranked):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=scores.get, reverse=True)[:top_n]


def hybrid_search(query: str, case_id: str, k: int = FINAL_K) -> list[str]:
    # imported here so rrf() can be tested without loading the embedding model
    from retrieval.vector_store import dense_search
    from retrieval.bm25_index import bm25_search

    dense = dense_search(query, case_id, k=DENSE_K)
    sparse = bm25_search(query, case_id, k=BM25_K)
    return rrf([dense, sparse], top_n=k)
