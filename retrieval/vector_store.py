"""Dense retrieval with ChromaDB. One collection, filtered by case_id."""
import chromadb
from sentence_transformers import SentenceTransformer
from config import CHROMA_DIR, EMBED_MODEL

_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
_collection = _client.get_or_create_collection("chunks", metadata={"hnsw:space": "cosine"})
_model = None


def _embedder():
    global _model
    if _model is None:
        _model = SentenceTransformer(EMBED_MODEL)
    return _model


def add_chunks(case_id: str, chunks: list[dict]) -> None:
    """Skip this if your embeddings are already stored; just make sure each
    stored item has id = your chunk ID and metadata {"case_id": ...}."""
    texts = [c["text"] for c in chunks]
    _collection.add(
        ids=[c["id"] for c in chunks],
        documents=texts,
        embeddings=_embedder().encode(texts, normalize_embeddings=True).tolist(),
        metadatas=[{"case_id": case_id, "page": c.get("page", 0), "doc": c.get("doc", "")}
                   for c in chunks],
    )


def dense_search(query: str, case_id: str, k: int = 20) -> list[str]:
    """Returns ranked chunk IDs (best first), restricted to one case."""
    q = _embedder().encode([query], normalize_embeddings=True).tolist()
    res = _collection.query(query_embeddings=q, n_results=k, where={"case_id": case_id})
    return res["ids"][0]
