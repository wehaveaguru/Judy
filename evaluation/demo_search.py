import json, glob
from retrieval.bm25_index import bm25_search
from retrieval.vector_store import dense_search
from retrieval.hybrid import hybrid_search

eval=json.load(open("legal_rag_retrieval_eval.json",mode="r"))
# ID -> record, so you can read what came back
lookup = {}
for path in glob.glob("processed/*.json"):
    for r in json.load(open(path, encoding="utf8")):
        lookup[f'{r["act_name"]}_s{r["section_number"]}'.replace(" ", "_")] = r

def show(label, ids):
    print(f"\n{label}")
    for i in ids[:5]:
        r = lookup.get(i)
        print("  ", i, "|", r["section_title"][:60] if r else "NOT IN LOOKUP")
for i in range(len(eval)):
    for q in eval[i]["question"]:
        print("\n=====", q)
        show("BM25", bm25_search(q, "statutes"))
        show("Dense", dense_search(q, "statutes"))
        show("Hybrid", hybrid_search(q, "statutes"))


