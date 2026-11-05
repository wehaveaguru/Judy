import json
from sentence_transformers import SentenceTransformer

# Load parsed sections
with open("processed/competition_act.json", "r",
          encoding="utf-8") as f:
    sections = json.load(f)

# Load embedding model
model = SentenceTransformer("all-MiniLM-L6-v2")

# Extract section text
texts = [section["text"] for section in sections]

# Generate embeddings
embeddings = model.encode(
    texts,
    show_progress_bar=True,
    normalize_embeddings=True
)

print("Total embeddings:", len(embeddings))
print("Embedding dimensions:", embeddings.shape)