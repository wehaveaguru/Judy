"""Dense retrieval with ChromaDB. One collection, filtered by case_id."""
from functools import lru_cache

from config import CHROMA_DIR, EMBED_MODEL


@lru_cache(maxsize=1)
def _collection():
    import chromadb
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    return client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})


@lru_cache(maxsize=1)
def _embedder():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(EMBED_MODEL)


def index_chunks(case_id: str, chunks: list[dict]) -> int:
    """Make the stored chunks match `chunks`. Only new or changed ones are embedded."""
    col = _collection()
    stored = col.get(where={"case_id": case_id}, include=["documents", "metadatas"])
    current = {i: doc for i, doc, meta in
               zip(stored["ids"], stored["documents"], stored["metadatas"])
               if meta.get("model") == EMBED_MODEL}
    changed = [c for c in chunks if current.get(c["id"]) != c["text"]]
    if changed:
        vectors = _embedder().encode([c["text"] for c in changed], batch_size=64,
                                     normalize_embeddings=True).tolist()
        col.upsert(ids=[c["id"] for c in changed], embeddings=vectors,
                   documents=[c["text"] for c in changed],
                   metadatas=[{"case_id": case_id, "section_id": c["section_id"],
                               "model": EMBED_MODEL} for c in changed])
    stale = list(set(stored["ids"]) - {c["id"] for c in chunks})
    if stale:
        col.delete(ids=stale)
    return len(chunks)


def dense_search(query: str, case_id: str, k: int = 20) -> list[str]:
    """Returns ranked chunk IDs (best first), restricted to one case."""
    q = _embedder().encode([query], normalize_embeddings=True).tolist()
    res = _collection().query(query_embeddings=q, n_results=k, where={"case_id": case_id},
                              include=[])
    return res["ids"][0]
