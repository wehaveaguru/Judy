"""
Split an India Code act PDF into one chunk per section using PyMuPDF.

Inputs
  1. The act PDF (e.g. A2019-35.pdf)
  2. sections_reference.txt: the section list copied from India Code's Sections tab,
     one section per line, exactly as shown there, e.g.
         Section 1 Short title, extent, commencement and application.
         Section 2 Definitions.
         Section 2A Some inserted section.

Output
  chunks.jsonl (one JSON object per section) and a validation report on screen.

Usage
  pip install pymupdf
  python split_act.py A2019-35.pdf sections_reference.txt --out chunks.jsonl
"""

import argparse
import bisect
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pymupdf

# ---- Act-level metadata: fill these in by hand and verify against India Code ----
ACT = {
    "act_name": "The Information Technology Act, 2000",
    "act_short_code": "ITA2000",
    "act_number": 21,
    "act_year": 2000,
    "jurisdiction": "India",
    "administering_ministry": "Ministry of Electronics and Information Technology (MeitY)",
    "language": "en",
    "source_url":"https://indiacode.gov.in/pdf-viewer/d41fe391-b9c0-40b1-afdc-ad034c7ac62f/770a7d02-48f2-4274-bab9-10d0f48ee264"
}


# Text stamped onto pages by the portal; it lands mid-line and even mid-word.
WATERMARKS = ["IndiaCode"]


# ---------------------------------------------------------------- extraction
def load_pages(pdf_path: str, sort: bool = True) -> list[str]:
    """Return the text of each page. sort=True orders blocks top-to-bottom,
    which can help with marginal headings; try sort=False if output looks odd."""
    doc = pymupdf.open(pdf_path)
    pages = [page.get_text("text", sort=sort) for page in doc]
    doc.close()
    return pages


def clean_pages(pages: list[str], repeat_ratio: float = 0.3) -> list[str]:
    """Drop page numbers and headers/footers that repeat on many pages."""
    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    counts = Counter()
    for p in pages:
        for w in WATERMARKS:
            p = p.replace(w, "\n")
        counts.update({norm(l) for l in p.splitlines() if norm(l)})
    threshold = max(3, int(len(pages) * repeat_ratio))
    repeated = {l for l, c in counts.items() if c >= threshold and len(l) < 120}

    cleaned = []
    for p in pages:
        for w in WATERMARKS:
            p = p.replace(w, "\n")
        keep = []
        for line in p.splitlines():
            n = norm(line)
            if n in repeated or re.fullmatch(r"\d{1,4}", n):
                continue
            keep.append(line.rstrip())
        cleaned.append("\n".join(keep))
    return cleaned


def join_pages(pages: list[str]) -> tuple[str, list[int]]:
    """Join pages into one string; return it plus each page's starting offset."""
    starts, parts, pos = [], [], 0
    for p in pages:
        starts.append(pos)
        parts.append(p)
        pos += len(p) + 1  # +1 for the "\n" separator
    return "\n".join(parts), starts


# ---------------------------------------------------------------- reference
def load_reference(path: str) -> list[dict]:
    refs = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^\s*Section\s+(\w+)\s+(.+?)\s*$", line)
        if m:
            refs.append({"number": m.group(1), "title": m.group(2)})
    if not refs:
        sys.exit("No sections parsed from the reference file. Check its format.")
    return refs


# ---------------------------------------------------------------- splitting
def section_pattern(number: str, title: str) -> re.Pattern:
    """Match '<number>.' followed by the first words of the title (whitespace- and
    case-tolerant). The number may start a line, or sit mid-line after sentence-ending
    punctuation and 2+ spaces, which happens when a page break or watermark glues
    the heading onto the previous line."""
    words = r"\s+".join(re.escape(w) for w in title.split()[:4])
    return re.compile(
        rf"(?:^[ \t]*|(?<=[.;:\]\)])[ \t]{{2,}}){re.escape(number)}\.\s*{words}",
        re.M | re.I,
    )


def find_section_starts(text: str, refs: list[dict]) -> dict[str, int]:
    """Walk the reference list in order, finding each section start after the previous."""
    starts: dict[str, int] = {}
    cursor = 0
    for i, ref in enumerate(refs):
        pat = section_pattern(ref["number"], ref["title"])
        if i == 0:
            # The first section appears twice (arrangement of sections + body).
            # Take the last match so we start in the body, not the table of contents.
            matches = list(pat.finditer(text))
            m = matches[-1] if matches else None
        else:
            m = pat.search(text, cursor)
        if m:
            starts[ref["number"]] = m.start()
            cursor = m.end()
    return starts


def find_chapters(text: str) -> list[tuple[int, str, str]]:
    """Return (offset, chapter_number, chapter_title) for each chapter heading."""
    chapters = []
    pat = re.compile(r"^[ \t]*CHAPTER\s+([IVXLC]+)[ \t]*\n+[ \t]*([^\n]+)", re.M)
    for m in pat.finditer(text):
        chapters.append((m.start(), m.group(1), m.group(2).strip().title()))
    return chapters


def build_chunks(text, page_starts, refs, starts, source_file):
    chapters = find_chapters(text)
    chapter_offsets = [c[0] for c in chapters]

    sched = re.search(
        r"^[ \t]*(THE\s+(FIRST\s+)?SCHEDULE|STATEMENT\s+OF\s+OBJECTS\s+AND\s+REASONS)",
        text, re.M | re.I,
    )
    text_end = len(text)
    ordered = [(r, starts[r["number"]]) for r in refs if r["number"] in starts]

    chunks = []
    for idx, (ref, start) in enumerate(ordered):
        if idx + 1 < len(ordered):
            end = ordered[idx + 1][1]
        else:
            end = sched.start() if sched and sched.start() > start else text_end
        body = text[start:end].strip()

        ci = bisect.bisect_right(chapter_offsets, start) - 1
        chap_num, chap_title = (chapters[ci][1], chapters[ci][2]) if ci >= 0 else (None, None)

        p_start = bisect.bisect_right(page_starts, start)  # 1-based page number
        p_end = bisect.bisect_right(page_starts, max(start, end - 1))

        chunks.append(
            {
                "chunk_id": f"{ACT['act_short_code'].lower()}-s{ref['number'].lower()}",
                **ACT,
                "chapter_number": chap_num,
                "chapter_title": chap_title,
                "section_number": ref["number"],
                "section_title": ref["title"],
                "text": body,
                "effective_date": None,  # fill from verified commencement notifications
                "amended_on": None,
                "status": "in_force",  # review manually for omitted/repealed sections
                "source_file": source_file,
                "page_range": [p_start, p_end],
                "downloaded_on": date.today().isoformat(),
                "text_hash": hashlib.sha256(body.encode("utf-8")).hexdigest()[:16],
                "parser": f"pymupdf-{pymupdf.VersionBind}",
            }
        )
    return chunks


# ---------------------------------------------------------------- validation
def validate(refs, starts, chunks) -> bool:
    ok = True
    print(f"\nExpected sections: {len(refs)}")
    print(f"Found sections:    {len(starts)}")

    missing = [r["number"] for r in refs if r["number"] not in starts]
    if missing:
        ok = False
        print(f"MISSING ({len(missing)}): {', '.join(missing)}")

    short = [c["section_number"] for c in chunks if len(c["text"]) < 60]
    if short:
        print(f"WARNING very short chunks (check these by eye): {', '.join(short)}")

    sizes = sorted(chunks, key=lambda c: len(c["text"]), reverse=True)[:3]
    print("Longest chunks:", [(c["section_number"], len(c["text"])) for c in sizes])

    print("PASS" if ok else "FAIL: fix the splitter or reference list before moving on")
    return ok


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("reference")
    ap.add_argument("--out", default="chunks.jsonl")
    ap.add_argument("--no-sort", action="store_true", help="disable block sorting")
    ap.add_argument("--dump", default=None, help="write cleaned full text here for inspection")
    args = ap.parse_args()

    pages = clean_pages(load_pages(args.pdf, sort=not args.no_sort))
    text, page_starts = join_pages(pages)
    if args.dump:
        Path(args.dump).write_text(text, encoding="utf-8")

    refs = load_reference(args.reference)
    starts = find_section_starts(text, refs)
    chunks = build_chunks(text, page_starts, refs, starts, Path(args.pdf).name)

    with open(args.out, "w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"Wrote {len(chunks)} chunks to {args.out}")

    validate(refs, starts, chunks)


if __name__ == "__main__":
    main()