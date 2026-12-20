"""Turn the raw text of each Act into one record per section.

How it works
  1. Read the Act's own "Arrangement of Sections" to learn which sections exist.
  2. Pull the page footnotes ("4. Subs. by s. 3, ibid. ...") out of the body, so
     they can't be mistaken for section headings.
  3. Walk the body in order, finding each section after the previous one.
  4. Attach each footnote to the section that refers to it.

Usage (from the project folder)
  python -m ingestion.parser            # rewrite processed/*.json
  python -m ingestion.parser --check    # report only, write nothing
"""
import argparse
import json
import re
import sys
from difflib import SequenceMatcher
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "raw"
OUT_DIR = PROJECT_DIR / "processed"

ACTS = [
    {"prefix": "COMP2002", "name": "Competition Act, 2002",
     "raw": "competition_act.txt", "out": "competition_act.json"},
    {"prefix": "CPA2019", "name": "Consumer Protection Act, 2019",
     "raw": "cleaned.txt", "out": "consumer_act.json"},
    {"prefix": "ITA2000", "name": "Information Technology Act, 2000",
     "raw": "it_act.txt", "out": "it_act.json"},
]

ENACTED = "BE it enacted by Parliament"
NUMBER = r"\d{1,3}(?:-?[A-Z]{1,2})?"
ORDINALS = {"FIRST": 1, "SECOND": 2, "THIRD": 3, "FOURTH": 4, "FIFTH": 5}

CHAPTER_RE = re.compile(r"^\s*(?:\d\[)?CHAPTER\s*([IVXLC]+[A-Z]?|\d+)\s*$")
SCHEDULE_RE = re.compile(
    r"^\s*(?:\d?\[)?THE (FIRST|SECOND|THIRD|FOURTH|FIFTH) SCHEDULE\b", re.M)

# A page footnote: "3. Ins. by ...", "1. 20th July, 2020.-...", "*. Vide ..."
FOOTNOTE_RE = re.compile(
    r"""^\s{0,9}(?P<mark>\*|\d{1,2})\.?\s+
        (?P<text>(?:
            Ins\.|Subs?\.|Words\ omitted|Added\b|Omitted\b|Vide\b|New\ Delhi,\ vide
          | \d{1,2}(?:st|nd|rd|th)\ \w+,\ \d{4} | \d{1,2}-\d{1,2}-\d{4}
          | Cls?\.\ \( | Clauses?\ \( | Sub-sections?\ \( | Certain\ words
          | Serial\ number | Section\ \d+[A-Z]*\ (?:shall|has)\ be(?:en)? | The\ .*\bomitted\b
        ).*)$""",
    re.X | re.I)
DATED_RE = re.compile(r"\d{1,2}(?:st|nd|rd|th) |\d{1,2}-\d|Vide|New Delhi", re.I)


def clean_space(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def plain(text: str) -> str:
    """Lower-case words only, without amendment markers such as '3['."""
    text = re.sub(r"\d{1,2}\[", " ", text)
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


# ------------------------------------------------------------ contents list
def read_contents(front: str) -> list[dict]:
    """Return every section listed in the Arrangement of Sections, in order."""
    front = front.split("ARRANGEMENT OF SECTIONS", 1)[1]
    # Two headings sometimes share a line ("6. Regulation ...   6A. Open offers")
    front = re.sub(rf"[ \t]{{3,}}(?={NUMBER}\.\s)", "\n", front)
    entries, open_entry = [], False
    for line in front.splitlines():
        m = re.match(rf"^\s*({NUMBER})\.\s+(.+?)\s*$", line)
        if m:
            entries.append({"number": m.group(1).replace("-", ""), "title": m.group(2)})
            open_entry = True
        elif not line.strip():
            open_entry = False
        elif open_entry and line != line.upper():   # capitals = a chapter name
            entries[-1]["title"] += " " + line.strip()
    for e in entries:
        e["omitted"] = bool(re.match(r"\[\s*Omitted", e["title"], re.I))
        e["title"] = clean_space(e["title"]).rstrip(".")
    return entries


# ---------------------------------------------------------------- footnotes
def split_footnotes(body: str) -> tuple[str, list[dict]]:
    """Remove page footnotes. Each note records the stretch of text it covers."""
    kept, notes, pos, page_start = [], [], 0, 0
    lines, i, in_block = body.splitlines(), 0, False
    block: list[dict] = []

    def close_block():
        nonlocal block, page_start
        for n in block:
            n["span"] = (page_start, pos)
        notes.extend(block)
        page_start, block = pos, []

    while i < len(lines):
        m = FOOTNOTE_RE.match(lines[i])
        if m:
            text = m.group("text").strip()
            dated = bool(DATED_RE.match(text))
            i += 1
            while i < len(lines) and lines[i].strip() and not FOOTNOTE_RE.match(lines[i]):
                # Commencement notes run until a blank line; amendment notes end
                # with a full stop or a closing bracket.
                if not dated and re.search(r"[.)]\s*$", text) and not text.endswith(" s."):
                    break
                text += " " + lines[i].strip()
                i += 1
            block.append({"mark": m.group("mark"), "text": clean_space(text)})
            in_block = True
            continue
        if in_block and lines[i].strip():
            close_block()
            in_block = False
        kept.append(lines[i])
        pos += len(lines[i]) + 1
        i += 1
    if block:
        close_block()
    return "\n".join(kept), notes


def uses_mark(text: str, mark: str) -> bool:
    if mark == "*":
        return bool(re.search(r"[A-Za-z]\*", text))
    # "2[words", "2***", "date1 ", and the glued form "266A." (note 2, section 66A)
    return bool(re.search(
        rf"(?<![\d.(]){mark}(?:\[|\*)|^\s*{mark}\d{{2}}-?[A-Z]\.|[A-Za-z,;)\]]{mark}(?![\d\w(])", text))


# ----------------------------------------------------------------- sections
def find_sections(body: str, entries: list[dict]) -> tuple[list, list[str]]:
    """Locate each listed section after the previous one."""
    found, problems, cursor = [], [], 0
    for e in entries:
        number = re.sub(r"(\d+)([A-Z]*)", r"\1-?\2", e["number"]) if e["number"][-1].isalpha() \
            else e["number"]
        pattern = re.compile(rf"(?:^[ \t]*|[ \t]{{3,}})((?:\d\[\s*)*(?:\d(?=\d{{2}}-?[A-Z]\.))?{number}\.)", re.M)
        candidates = list(pattern.finditer(body, cursor))
        best = None
        for c in candidates:
            after = body[c.end():c.end() + 400]
            if e["omitted"]:
                if re.search(r"Omitted", after[:300]):
                    best = c
                    break
                continue
            want = plain(e["title"])
            heading = plain(re.split(r"[—–]", after, maxsplit=1)[0])
            scores = [SequenceMatcher(None, want, got, autojunk=False).ratio()
                      for got in (heading, plain(after)[:len(want)])]
            if max(scores) >= 0.75:
                best = c
                break
        if best is None and candidates and not e["omitted"]:
            best = candidates[0]
            problems.append(f"{e['number']}: heading differs from contents list "
                            f"({clean_space(body[best.end():best.end() + 70])!r})")
        if best is None:
            problems.append(f"{e['number']}: NOT FOUND")
            continue
        found.append((best.start(1), e))
        cursor = best.end()
    return found, problems


def find_chapters(body: str) -> list[tuple[int, str]]:
    chapters, pos = [], 0
    lines = body.splitlines()
    offsets = []
    for line in lines:
        offsets.append(pos)
        pos += len(line) + 1
    for i, line in enumerate(lines):
        if not CHAPTER_RE.match(line):
            continue
        name = []
        for nxt in lines[i + 1:i + 8]:
            # A section can start on the same line as the chapter name
            nxt = re.split(r"\s{3,}(?=(?:\d\[)?\d+[A-Z]*\. )", nxt)[0]
            if not nxt.strip():
                if name:
                    break
                continue
            # Ignore markers and stray lower case such as "2[ELECTRONIC ...]"
            if sum(c.islower() for c in nxt) > 3 or re.match(r"^\s*(?:\d\[)?\d+[A-Z]*\.", nxt):
                break
            name.append(nxt.strip())
        title = re.sub(r"\d\[|\]", "", clean_space(" ".join(name)))
        chapters.append((offsets[i], title))
    return chapters


def tidy(text: str) -> str:
    """Drop centred sub-headings left dangling at the end, and extra blank lines."""
    lines = text.rstrip().splitlines()
    while len(lines) > 1 and (
            not lines[-1].strip()
            or re.fullmatch(r"\s*_+\s*", lines[-1])
            or re.match(r"^\s{20,}[A-Z][^.;:]*$", lines[-1])):
        lines.pop()
    return re.sub(r"\n\s*\n(?:\s*\n)+", "\n\n", "\n".join(lines)).strip()


def parse_act(act: dict) -> tuple[list[dict], list[str]]:
    raw = (RAW_DIR / act["raw"]).read_text(encoding="utf-8")
    front, body = raw.split(ENACTED, 1)
    body = body.split("STATEMENT OF OBJECTS AND REASONS", 1)[0]
    as_on = re.search(r"\[As on the ([^\]]+)\]", front)

    entries = read_contents(front)
    body, notes = split_footnotes(body)
    chapters = find_chapters(body)
    schedules = list(SCHEDULE_RE.finditer(body))
    sections_end = schedules[0].start() if schedules else len(body)
    found, problems = find_sections(body[:sections_end], entries)

    pieces = []
    for i, (start, e) in enumerate(found):
        end = found[i + 1][0] if i + 1 < len(found) else sections_end
        end = min([end] + [c for c, _ in chapters if start < c < end])
        chapter = [name for c, name in chapters if c < start]
        digits, letters = re.fullmatch(r"(\d+)([A-Z]*)", e["number"]).groups()
        title = e["title"]
        if e["omitted"]:
            m = re.search(r"\.\s*\[(.+?)\.?\]", clean_space(body[start:end]))
            title = m.group(1) if m else "Omitted"
        pieces.append((start, end, {
            "id": f"{act['prefix']}_S{int(digits):03d}{letters}",
            "section_number": e["number"], "section_title": title,
            "chapter_name": chapter[-1] if chapter else None,
            "status": "omitted" if e["omitted"] else "in_force"}))
    for i, s in enumerate(schedules):
        end = schedules[i + 1].start() if i + 1 < len(schedules) else len(body)
        label = f"{s.group(1).title()} Schedule"
        omitted = "Omitted" in body[s.start():end][:120]
        pieces.append((s.start(), end, {
            "id": f"{act['prefix']}_SCH{ORDINALS[s.group(1)]}",
            "section_number": label, "section_title": label, "chapter_name": None,
            "status": "omitted" if omitted else "in_force"}))

    records, attached = [], set()
    for start, end, meta in pieces:
        own = []
        for n, note in enumerate(notes):
            lo, hi = max(start, note["span"][0]), min(end, note["span"][1])
            if lo < hi and uses_mark(body[lo:hi], note["mark"]):
                own.append(f"{note['mark']} {note['text']}")
                attached.add(n)
        records.append({
            "id": meta["id"], "act_name": act["name"],
            "section_number": meta["section_number"],
            "section_title": meta["section_title"],
            "chapter_name": meta["chapter_name"], "jurisdiction": "India",
            "status": meta["status"], "as_on": as_on.group(1) if as_on else None,
            "source_file": act["raw"], "text": tidy(body[start:end]),
            "amendment_notes": own})
    loose = [notes[i]["text"] for i in range(len(notes)) if i not in attached]
    if loose:
        problems.append(f"{len(loose)} of {len(notes)} footnotes not linked to a section: {loose}")
    return records, problems


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="report only, write nothing")
    args = ap.parse_args()
    failed = False
    for act in ACTS:
        records, problems = parse_act(act)
        active = sum(r["status"] == "in_force" for r in records)
        print(f"{act['name']}: {len(records)} records "
              f"({active} in force, {len(records) - active} omitted)")
        for p in problems:
            print("  -", p)
        if any("NOT FOUND" in p for p in problems):
            failed = True
            print("  ! not written: a listed section is missing")
        elif not args.check:
            (OUT_DIR / act["out"]).write_text(
                json.dumps(records, indent=4, ensure_ascii=False), encoding="utf-8")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
