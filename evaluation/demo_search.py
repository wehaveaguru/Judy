"""Score search against the question set.

  python -m evaluation.demo_search            # scores and misses
  python -m evaluation.demo_search --show     # also print what came back

recall@k = the share of the expected sections that appear in the top k results.
"""
import argparse
import json
from pathlib import Path

from config import STATUTES
from retrieval.bm25_index import bm25_search
from retrieval.hybrid import hybrid_search, search_chunks, to_sections
from retrieval.statutes import heading, load_sections
from retrieval.vector_store import dense_search

QUESTIONS = Path(__file__).with_name("legal_rag_retrieval_eval.json")
METHODS = {
    "BM25": lambda q: to_sections(bm25_search(q, STATUTES, k=40)),
    "Dense": lambda q: to_sections(dense_search(q, STATUTES, k=40)),
    "Fused": lambda q: to_sections(search_chunks(q, STATUTES)),
    "Hybrid": lambda q: hybrid_search(q, STATUTES),   # what the app uses
}


def recall(expected: list[str], results: list[str], k: int) -> float:
    return len(set(expected) & set(results[:k])) / len(expected)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--show", action="store_true", help="print results per question")
    args = ap.parse_args()
    questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    sections = load_sections()
    unknown = {i for q in questions for i in q["relevant_chunk_ids"]} - set(sections)
    if unknown:
        raise SystemExit(f"The question set expects unknown section IDs: {sorted(unknown)}")

    for name, search in METHODS.items():
        results = [search(q["question"]) for q in questions]
        groups = {"All": range(len(questions))}
        for i, q in enumerate(questions):
            groups.setdefault(q["case_id"].rsplit("_", 1)[0], []).append(i)
        print(f"\n{name:<14}recall@1  @5    @10")
        for group, idx in groups.items():
            row = [sum(recall(questions[i]["relevant_chunk_ids"], results[i], k)
                       for i in idx) / len(idx) for k in (1, 5, 10)]
            print(f"  {group:<12}" + "  ".join(f"{v:>5.0%}" for v in row))
        for q, found in zip(questions, results):
            if recall(q["relevant_chunk_ids"], found, 5) < 1 or args.show:
                print(f"  {q['case_id']}: expected {q['relevant_chunk_ids']}, got {found[:5]}")
                if args.show:
                    for i in found[:5]:
                        print("      ", heading(sections[i]))


if __name__ == "__main__":
    main()
