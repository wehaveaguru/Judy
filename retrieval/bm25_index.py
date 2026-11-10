"""Per-case BM25 index. Chunk = {"id": str, "text": str, ...metadata}."""
import pickle
import re
from rank_bm25 import BM25Okapi
from config import INDEX_DIR

_cache = {}   # case_id -> (bm25, chunk_ids)


def tokenize(text: str) -> list[str]:
    # Keeps numbers and short tokens: "Section 138", "14.2", "2023" all matter in legal text.
    return re.findall(r"\w+", text.lower())


def _path(case_id: str):
    return INDEX_DIR / case_id / "bm25.pkl"


def build_bm25(case_id: str, chunks: list[dict]) -> None:
    """Call after ingestion, and again whenever documents are added to the case."""
    chunk_ids = [c["id"] for c in chunks]
    bm25 = BM25Okapi([tokenize(c["text"]) for c in chunks])
    _path(case_id).parent.mkdir(parents=True, exist_ok=True)
    with open(_path(case_id), "wb") as f:
        pickle.dump({"bm25": bm25, "chunk_ids": chunk_ids}, f)
    _cache[case_id] = (bm25, chunk_ids)       # refresh cache


def _load(case_id: str):
    if case_id not in _cache:
        with open(_path(case_id), "rb") as f:
            data = pickle.load(f)
        _cache[case_id] = (data["bm25"], data["chunk_ids"])
    return _cache[case_id]


def bm25_search(query: str, case_id: str, k: int = 20) -> list[str]:
    """Returns ranked chunk IDs (best first)."""
    bm25, chunk_ids = _load(case_id)
    scores = bm25.get_scores(tokenize(query))
    ranked = sorted(range(len(chunk_ids)), key=lambda i: scores[i], reverse=True)[:k]
    return [chunk_ids[i] for i in ranked if scores[i] > 0]   # drop zero-score non-matches
