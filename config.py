from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent
PROCESSED_DIR = PROJECT_DIR / "processed"
DATA_DIR = PROJECT_DIR / "data"
INDEX_DIR = DATA_DIR / "indexes"          # BM25 files live here, one folder per case
CHROMA_DIR = DATA_DIR / "chroma"          # the only vector database the app uses
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"   # rebuild the index if you change this
STATUTES = "statutes"                     # case_id used for the Acts

CHUNK_CHARS = 800  # the embedding model reads about 256 tokens, so keep chunks short
DENSE_K = 40       # chunks from the vector search
BM25_K = 40        # chunks from BM25
FINAL_K = 10       # sections after fusion
RRF_K = 60         # standard RRF constant
