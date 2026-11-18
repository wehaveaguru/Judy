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





def dense_search(query: str, case_id: str, k: int = 20) -> list[str]:
    """Returns ranked chunk IDs (best first), restricted to one case."""
    q = _embedder().encode([query], normalize_embeddings=True).tolist()
    res = _collection.query(query_embeddings=q, n_results=k, where={"case_id": case_id})
    return res["ids"][0]
