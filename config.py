from pathlib import Path
PROJECT_DIR=Path(__file__).resolve().parent
DATA_DIR = Path("data")
INDEX_DIR = DATA_DIR / "indexes"          # BM25 files live here, one folder per case
CHROMA_DIR = DATA_DIR / "chroma"
EMBED_MODEL = "sentence-transformers/all-MiniLM-L6-v2"   # use whatever model you embedded with!

DENSE_K = 20      # candidates from the vector search
BM25_K = 20       # candidates from BM25
FINAL_K = 10      # results after fusion
RRF_K = 60        # standard RRF constant
