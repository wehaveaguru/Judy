import chromadb
import json
from embeddings import model, embeddings

def question(qn:str):
    query_embedding = model.encode(
    qn,
    normalize_embeddings=True
).tolist()


    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=5
    )
    return results

def llm():
    ...

def embed_question(query:str,collection):
    question = query

    query_embedding = model.encode(
        question,
        normalize_embeddings=True
    ).tolist()

    # 6. Retrieve relevant sections
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=5
    )

    # 7. Display results
    for i in range(len(results["ids"][0])):
        print("\nSection:", results["metadatas"][0][i]["section_number"])
        print("Title:", results["metadatas"][0][i]["section_title"])
        print("Content:", results["documents"][0][i])
        print("Distance:", results["distances"][0][i])

# # 1. Load parsed legal sections
# with open("processed/competition_act.json", "r", encoding="utf-8") as f:
#     sections = json.load(f)

# # 2. Prepare ChromaDB data
# ids = [section["id"] for section in sections]

# documents = [
#     section["text"] for section in sections
# ]

# metadatas = [
#     {
#         "act_name": section["act_name"],
#         "section_number": section["section_number"],
#         "section_title": section["section_title"],
#         "chapter_name": section["chapter_name"],
#         "jurisdiction": section["jurisdiction"]
#     }
#     for section in sections
# ]

# 3. Initialize persistent ChromaDB
chroma_client = chromadb.PersistentClient(
    path="./chroma_db"
)

collection = chroma_client.get_or_create_collection(
    name="indian_laws"
)

# # 4. Store sections and their embeddings
# collection.upsert(
#     ids=ids,
#     documents=documents,
#     metadatas=metadatas,
#     embeddings=embeddings.tolist()
# )

# print("Successfully stored", collection.count(), "sections!")

# 5. Embed the user's question using the SAME model




