"""Loads the parsed Acts and splits them into searchable chunks.

Section IDs look like ITA2000_S066C. Chunk IDs add a part number: ITA2000_S066C#0.
"""
import json
import re
from functools import lru_cache

from config import CHUNK_CHARS, PROCESSED_DIR


@lru_cache(maxsize=1)
def load_sections() -> dict[str, dict]:
    sections = {}
    for path in sorted(PROCESSED_DIR.glob("*.json")):
        for record in json.loads(path.read_text(encoding="utf-8")):
            if record["id"] in sections:
                raise ValueError(f"Duplicate section ID: {record['id']}")
            sections[record["id"]] = record
    return sections


def section_of(chunk_id: str) -> str:
    return chunk_id.split("#", 1)[0]


def label(record: dict) -> str:
    number = record["section_number"]
    return number if "Schedule" in number else f"Section {number}"


def heading(record: dict) -> str:
    return f"{record['act_name']}, {label(record)}: {record['section_title']}"


def split_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Pack whole paragraphs (sub-sections, clauses) into chunks of about `limit`."""
    units = []
    for para in re.split(r"\n\s*\n", text):
        # A paragraph that is too long on its own is split between lines.
        units += [para] if len(para) <= limit else para.splitlines()
    parts, current = [], ""
    for unit in units:
        if current and len(current) + len(unit) > limit:
            parts.append(current)
            current = ""
        current = f"{current}\n{unit}" if current else unit
    return parts + [current] if current else parts


def searchable(text: str) -> str:
    """Remove amendment markers ("3[", "]", "2***") that only add noise to search."""
    text = re.sub(r"\b\d{1,2}\[", "", text)
    text = re.sub(r"\d?\*+|\]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def chunk_section(record: dict) -> list[dict]:
    return [{"id": f"{record['id']}#{i}", "section_id": record["id"], "raw": part,
             "text": f"{heading(record)}\n{searchable(part)}"}
            for i, part in enumerate(split_text(record["text"]))]


def build_chunks() -> list[dict]:
    return [c for record in load_sections().values() for c in chunk_section(record)]
