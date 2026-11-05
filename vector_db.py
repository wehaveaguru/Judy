import chromadb
import json
from embeddings import embeddings
chroma_client = chromadb.Client()
doc1=""
with open("processed/consumer_act.json","r") as f:
    doc1=json.load(f)

collection = chroma_client.create_collection(name="indian_laws")
collection.upsert(
    ids=["id1"],
    documents=[doc1],
    embeddings=embeddings
)


results = collection.query(
    query_texts=["Who is considered a consumer under this Act?"], # Chroma will embed this for you
    n_results=2 # how many results to return
)
print(results)