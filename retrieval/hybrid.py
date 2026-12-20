"""Combines keyword and meaning-based search, then groups chunks into sections."""
import re
from functools import lru_cache

from config import BM25_K, DENSE_K, FINAL_K, RRF_K, STATUTES
from retrieval.statutes import build_chunks, load_sections, section_of


def rrf(ranked_lists: list[list[str]], k: int = RRF_K, top_n: int | None = FINAL_K) -> list[str]:
    """Reciprocal Rank Fusion: score = sum of 1 / (k + rank) across lists."""
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, chunk_id in enumerate(ranked):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=scores.get, reverse=True)[:top_n]


def to_sections(chunk_ids: list[str]) -> list[str]:
    """Section IDs in order of their best chunk."""
    return list(dict.fromkeys(section_of(c) for c in chunk_ids))


ACT_NAMES = {"ITA2000": r"information technology|\bit act\b|\bi\.t\. act\b",
             "CPA2019": r"consumer protection", "COMP2002": r"competition (act|commission)"}


def named_acts(text: str) -> list[str]:
    return [prefix for prefix, pattern in ACT_NAMES.items() if re.search(pattern, text)]


@lru_cache(maxsize=1)
def definitions() -> list[tuple[str, str]]:
    """(term, chunk ID) for every term the Acts define: “consumer” means ..."""
    found = []
    for c in build_chunks():
        for term in re.findall(r"“([^”]{2,60})”[^“”;]{0,120}?\b(?:means|includes)\b", c["text"]):
            found.append((term.strip().lower(), c["id"]))
    return found


def defining_chunks(query: str) -> list[str]:
    """Chunks defining a term the question asks about, longest term first."""
    text = query.lower()
    if not re.search(r"\b(who|what) (is|are|constitutes?|counts?)\b|\bdefin|\bmean", text):
        return []
    acts = named_acts(text)
    for pattern in ACT_NAMES.values():      # "consumer" in an Act's name isn't the topic
        text = re.sub(pattern, " ", text)
    hits = [(term, c) for term, c in definitions()
            if re.search(rf"\b{re.escape(term)}s?\b", text)
            and (not acts or c.split("_")[0] in acts)]
    hits = [(t, c) for t, c in hits if not any(t != u and t in u for u, _ in hits)]
    return list(dict.fromkeys(c for _, c in sorted(hits, key=lambda h: -len(h[0]))))


def named_sections(query: str) -> list[str]:
    """Sections the question names outright, e.g. "Section 66C of the IT Act".

    Used only when the question also says which Act it means, because most
    section numbers exist in every Act.
    """
    text = query.lower()
    wanted = named_acts(text)
    if len(wanted) != 1:
        return []
    ids = []
    for group in re.findall(r"\bsections?\s+((?:\d+[a-z]*(?:\s*(?:,|and|or|&)\s*)?)+)", text):
        for digits, letters in re.findall(r"(\d+)([a-z]?)(?![a-z])", group):
            ids.append(f"{wanted[0]}_S{int(digits):03d}{letters.upper()}")
    return [i for i in dict.fromkeys(ids) if i in load_sections()]


def named_clauses(query: str) -> list[str]:
    """Chunks holding a clause the question names, e.g. clause (7) for "Section 2(7)"."""
    found = []
    for number, clause in re.findall(r"\bsections?\s+(\d+[a-z]*)\s*\((\w{1,4})\)", query.lower()):
        for section in named_sections(f"{query} section {number}"):
            if section.split("_S")[1].lstrip("0").lower() != number:
                continue
            found += [c["id"] for c in build_chunks() if c["section_id"] == section
                      and re.search(rf"(?m)^\W*(?:\d+\[)?\({clause}\)", c["raw"])][:1]
    return list(dict.fromkeys(found))


def search_chunks(query: str, case_id: str) -> list[str]:
    # imported here so rrf() can be tested without loading the embedding model
    from retrieval.bm25_index import bm25_search
    from retrieval.vector_store import dense_search
    ranked = rrf([dense_search(query, case_id, k=DENSE_K),
                  bm25_search(query, case_id, k=BM25_K),
                  defining_chunks(query) if case_id == STATUTES else []], top_n=None)
    named = named_clauses(query) if case_id == STATUTES else []
    return list(dict.fromkeys(named + ranked))


def hybrid_search(query: str, case_id: str, k: int = FINAL_K) -> list[str]:
    """Returns ranked section IDs (best first)."""
    ranked = to_sections(search_chunks(query, case_id))
    named = named_sections(query) if case_id == STATUTES else []
    return rrf([ranked, named], top_n=k)
