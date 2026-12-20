"""Search IDs match the Acts, and quality stays above the agreed level."""
import json
import unittest

from agents import TOP_SECTIONS, build_context
from config import STATUTES
from evaluation.demo_search import QUESTIONS, recall
from retrieval.bm25_index import _load
from retrieval.hybrid import hybrid_search, named_clauses, named_sections
from retrieval.statutes import build_chunks, load_sections
from retrieval.vector_store import _collection


class SearchTest(unittest.TestCase):
    def test_both_indexes_hold_the_current_chunks(self):
        chunks = {c["id"]: c["text"] for c in build_chunks()}
        self.assertEqual(set(_load(STATUTES)[1]), set(chunks))
        stored = _collection().get(where={"case_id": STATUTES}, include=["documents"])
        self.assertEqual(dict(zip(stored["ids"], stored["documents"])), chunks)

    def test_named_sections(self):
        self.assertEqual(named_sections("Sections 43 and 66C of the IT Act"),
                         ["ITA2000_S043", "ITA2000_S066C"])
        self.assertEqual(named_sections("What does section 43 say?"), [])

    def test_a_named_clause_is_always_included(self):
        q = "How long is the lease, and what does section 2(7) of the Consumer Protection Act say?"
        self.assertEqual(len(named_clauses(q)), 1)
        self.assertIn("“consumer” means", build_context(q, hybrid_search(q, STATUTES, k=2)))
        self.assertEqual(named_clauses("What does section 2(7) say?"), [])

    def test_definition_questions_reach_the_definition(self):
        for q, phrase in (
                ("Who is a consumer under the Consumer Protection Act?", "“consumer” means"),
                ("What is an intermediary under the IT Act?", "“intermediary”"),
                ("What is the meaning of cartel?", "“cartel” includes")):
            context = build_context(q, hybrid_search(q, STATUTES, k=TOP_SECTIONS))
            self.assertIn(phrase, context, q)

    def test_recall_at_5(self):
        questions = json.loads(QUESTIONS.read_text(encoding="utf-8"))
        results = [hybrid_search(q["question"], STATUTES) for q in questions]
        self.assertTrue(all(i in load_sections() for r in results for i in r))
        score = sum(recall(q["relevant_chunk_ids"], r, 5)
                    for q, r in zip(questions, results)) / len(questions)
        self.assertGreaterEqual(score, 0.85)


if __name__ == "__main__":
    unittest.main()
