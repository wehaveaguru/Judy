"""Rebuild everything search needs from the raw Acts.

  python build_index.py                # parse the Acts, then index them
  python build_index.py --skip-parse   # index the existing processed/*.json
"""
import argparse
import sys

from config import STATUTES
from ingestion import parser
from retrieval.bm25_index import build_bm25
from retrieval.statutes import build_chunks, load_sections
from retrieval.vector_store import index_chunks


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-parse", action="store_true")
    args = ap.parse_args()
    if not args.skip_parse:
        sys.argv = sys.argv[:1]
        if parser.main():
            print("Stopped: fix the parsing problems above first.")
            return 1
    chunks = build_chunks()
    build_bm25(STATUTES, chunks)
    stored = index_chunks(STATUTES, chunks)
    print(f"Indexed {len(load_sections())} sections as {stored} chunks.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
