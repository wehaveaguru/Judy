"""Reads the user's own documents on this computer and finds the relevant parts.

PDF, Word, text and image files are supported. Pages without text are treated as
scans and read with OCR. Only the extracted text is kept, in data/documents, which
Git ignores. It must never go in data/chroma, because that folder is committed.
"""
import io
import json
import logging
import re
import shutil
import threading
import time
import unicodedata
import uuid
import zipfile
from collections.abc import Iterator
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Plus

from config import DATA_DIR
from retrieval.bm25_index import tokenize
from retrieval.hybrid import rrf
from retrieval.statutes import split_text

log = logging.getLogger(__name__)

STORE = DATA_DIR / "documents"
MAX_BYTES = 25 * 1024 * 1024
MAX_PAGES = 300
MAX_SCANNED = 40              # OCR takes several seconds a page
MAX_PER_CHAT = 5
PART_CHARS = 3000             # files without pages are divided into parts
SCAN_DPI = 170
CLEAR_SCAN = 0.8              # below this average confidence, warn the user
PAGE_ID = re.compile(r"DOC_([0-9A-F]{8})_P(\d{3})")
_pdf_lock, _ocr_lock = threading.Lock(), threading.Lock()      # neither library is thread-safe

ANALYSIS_TOPICS = [
    "agreement between parties name address", "date term duration expiry commencement renewal",
    "payment amount rent fee deposit price interest", "shall obligation duty responsible must",
    "termination notice breach default", "penalty liability indemnity damages limitation",
    "dispute jurisdiction arbitration governing law court", "order judgment held relief claim complaint",
]


class DocumentError(Exception):
    """Carries a message that is safe to show to the user."""


# ------------------------------------------------------------------- reading
@lru_cache(maxsize=1)
def _ocr_engine():
    from rapidocr import RapidOCR
    logging.getLogger("RapidOCR").setLevel(logging.WARNING)
    return RapidOCR()


def read_image(pixels: np.ndarray) -> tuple[str, float]:
    """Text in an image (height x width x BGR), and how sure the OCR was (0 to 1)."""
    with _ocr_lock:
        result = _ocr_engine()(pixels)
    if result is None or not result.txts:
        return "", 0.0
    lines, last_bottom = [], None
    for box, text in zip(result.boxes, result.txts):
        top, bottom = min(p[1] for p in box), max(p[1] for p in box)
        if last_bottom is not None and top - last_bottom > (bottom - top) * 0.8:
            lines.append("")          # a clear gap starts a new paragraph
        lines.append(text)
        last_bottom = bottom
    return "\n".join(lines), float(np.mean(result.scores))


def _pixels(page) -> np.ndarray:
    import pymupdf
    scale = min(SCAN_DPI / 72, 3000 / max(page.rect.width, page.rect.height, 1))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(pix.h, pix.stride)[:, :pix.w * 3] \
        .reshape(pix.h, pix.w, 3)[:, :, ::-1].copy()


def _read_with_pymupdf(data: bytes, kind: str) -> Iterator[dict]:
    import pymupdf
    try:
        with _pdf_lock:
            pdf = pymupdf.open(stream=data, filetype=kind)
            locked, count = pdf.needs_pass, len(pdf)
    except Exception:
        raise DocumentError("This file couldn't be opened. It may be damaged.") from None
    if locked:
        raise DocumentError("This PDF has a password. Save a copy without one, then add it again.")
    if count > MAX_PAGES:
        raise DocumentError(f"This file has {count} pages. The limit is {MAX_PAGES}.")
    scanned = 0
    for number in range(count):
        with _pdf_lock:
            page = pdf[number]
            text = page.get_text(sort=True)
            blank = len(re.sub(r"\W", "", text)) < 30
            pixels = _pixels(page) if blank and (kind != "pdf" or page.get_images() or page.get_drawings()) else None
        score = None
        if pixels is not None:
            scanned += 1
            if scanned > MAX_SCANNED:
                raise DocumentError(f"This file has more than {MAX_SCANNED} scanned pages. "
                                    "Split it, then add the parts you need.")
            found, score = read_image(pixels)
            text = found or text
        yield {"text": text, "score": score, "of": count}


def _read_docx(data: bytes) -> str:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 200 * 1024 * 1024:
                raise DocumentError("This Word file is too large once opened.")
        from docx import Document
        from docx.table import Table
        out = []
        for item in Document(io.BytesIO(data)).iter_inner_content():
            if isinstance(item, Table):
                for row in item.rows:
                    cells = list(dict.fromkeys(c.text.strip() for c in row.cells))
                    out.append(" | ".join(c for c in cells if c))
            else:
                out.append(item.text)
        return "\n\n".join(t for t in out if t.strip())
    except DocumentError:
        raise
    except Exception:
        raise DocumentError("This Word file couldn't be opened. It may be damaged.") from None


def _kind(name: str, data: bytes) -> str:
    """Decided by the file's content, not only its name."""
    if data[:1024].lstrip().startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\x89PNG"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"PK") and name.lower().endswith(".docx"):
        return "docx"
    if name.lower().endswith((".txt", ".md")) and b"\0" not in data[:4096].replace(b"\xff\xfe", b""):
        return "txt"
    if name.lower().endswith(".doc"):
        raise DocumentError("Old Word files (.doc) aren't supported. Save it as .docx or PDF first.")
    raise DocumentError("This file type isn't supported. Use PDF, Word (.docx), text, PNG or JPG.")


def _clean(text: str) -> str:
    # PDFs often store "ff" or "fi" as one character, which would break search and quotations
    text = re.sub("[\ufb00-\ufb06]", lambda m: unicodedata.normalize("NFKC", m[0]), text)
    text = re.sub(r"[^\S\n]+", " ", text.replace("\x00", "").replace("\r\n", "\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.strip() for line in text.split("\n"))).strip()


def add(name: str, data: bytes) -> Iterator[dict]:
    """Read and store a file, yielding progress. The last event is {"type": "document", ...}."""
    name = re.sub(r"[\x00-\x1f\x7f\[\]]", " ", name.replace("\\", "/").split("/")[-1]).strip()[-120:] or "Document"
    if not data:
        raise DocumentError("This file is empty.")
    if len(data) > MAX_BYTES:
        raise DocumentError(f"This file is larger than {MAX_BYTES // 1024 // 1024} MB.")
    kind, pages, unit = _kind(name, data), [], "Page"
    if kind in ("docx", "txt"):
        unit = "Part"
        text = _read_docx(data) if kind == "docx" else _decode(data)
        parts = split_text(_clean(text), PART_CHARS)
        pages = [{"text": p, "score": None} for p in parts]
        if len(pages) > MAX_PAGES:
            raise DocumentError("This file has too much text. Split it, then add the parts you need.")
    else:
        for page in _read_with_pymupdf(data, kind):
            pages.append({"text": _clean(page["text"]), "score": page["score"]})
            yield {"type": "reading", "done": len(pages), "of": page["of"]}
    if not any(p["text"] for p in pages):
        raise DocumentError("No readable text was found in this file.")

    scores = [p["score"] for p in pages if p["score"] is not None]
    info = {"id": uuid.uuid4().hex[:8].upper(), "name": name, "unit": unit, "pages": len(pages),
            "scanned": len(scores), "unclear": bool(scores) and float(np.mean(scores)) < CLEAR_SCAN,
            "added": int(time.time())}
    yield {"type": "indexing"}
    chunks = [{"page": n, "text": part[i:i + 1200]} for n, p in enumerate(pages, 1) if p["text"]
              for part in split_text(p["text"]) for i in range(0, len(part), 1200)]
    folder, temp = STORE / info["id"], STORE / f".{info['id']}"
    temp.mkdir(parents=True)
    try:
        np.save(temp / "vectors.npy", _embed([c["text"] for c in chunks]))
        (temp / "document.json").write_text(
            json.dumps({"info": info, "pages": pages, "chunks": chunks}, ensure_ascii=False), encoding="utf-8")
        temp.rename(folder)
    except BaseException:
        shutil.rmtree(temp, ignore_errors=True)
        raise
    yield {"type": "document", **info}


def _decode(data: bytes) -> str:
    for encoding in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentError("The text in this file couldn't be read.")


def _embed(texts: list[str]) -> np.ndarray:
    from retrieval.vector_store import _embedder
    return np.asarray(_embedder().encode(texts, batch_size=64, normalize_embeddings=True), dtype=np.float32)


# ------------------------------------------------------------------- storage
def _load(doc_id: str) -> dict | None:
    if not re.fullmatch(r"[0-9A-F]{8}", doc_id) or not (STORE / doc_id / "document.json").exists():
        return None
    return json.loads((STORE / doc_id / "document.json").read_text(encoding="utf-8"))


def info(doc_id: str) -> dict | None:
    doc = _load(doc_id)
    return doc and doc["info"]


def delete(doc_id: str) -> bool:
    if _load(doc_id) is None:
        return False
    shutil.rmtree(STORE / doc_id)
    return True


def _record(doc: dict, page: int, text: str | None = None) -> dict:
    details, source = doc["info"], doc["pages"][page - 1]
    return {"id": f"DOC_{details['id']}_P{page:03d}", "kind": "document", "section_title": details["name"],
            "place": f"{details['unit']} {page} of {details['pages']}", "court": "", "date": "", "url": "",
            "note": "Read from a scan, so check it against the original." if source["score"] is not None else "",
            "text": source["text"] if text is None else text, "status": "in_force", "amendment_notes": []}


def page(source_id: str) -> dict | None:
    """The full text of one cited page."""
    match = PAGE_ID.fullmatch(source_id)
    doc = _load(match[1]) if match else None
    if not doc or not 1 <= int(match[2]) <= len(doc["pages"]):
        return None
    return _record(doc, int(match[2]))


# -------------------------------------------------------------------- search
def find(doc_ids: list[str], query: str, limit: int, analyse: bool = False) -> tuple[list[dict], bool]:
    """Pages holding the best matches, cut to about `limit` characters in all.

    Also says whether everything was included. Gaps are shown as [...].
    """
    docs = [d for d in (_load(i) for i in doc_ids) if d]
    chunks = [(d, n) for d in docs for n in range(len(d["chunks"]))]
    if not chunks:
        return [], True
    texts = [d["chunks"][n]["text"] for d, n in chunks]
    if sum(map(len, texts)) <= limit:
        order = range(len(chunks))
    else:
        words = [tokenize(t) or ["-"] for t in texts]
        keyword = BM25Plus(words)
        vectors = np.concatenate([np.load(STORE / d["info"]["id"] / "vectors.npy") for d in docs])

        def ranked(question: str) -> list[int]:
            asked = tokenize(question)
            best = np.argsort(-keyword.get_scores(asked))
            # BM25Plus scores every chunk above zero, so keep only those sharing a word
            return rrf([[i for i in best if not set(asked).isdisjoint(words[i])][:40],
                        list(np.argsort(-(vectors @ _embed([question])[0]))[:40])], top_n=None)

        if analyse:      # the opening and end of each file, then the best match for each topic in turn
            edges = [i for i, (d, n) in enumerate(chunks) if n < 2 or n == len(d["chunks"]) - 1]
            topics = [ranked(t) for t in ANALYSIS_TOPICS]
            order = edges + [t[r] for r in range(6) for t in topics if r < len(t)]
        else:
            order = ranked(query)
    keep, used = set(), 0
    for i in dict.fromkeys(int(i) for i in order):
        if used + len(texts[i]) <= limit:
            keep.add(i)
            used += len(texts[i])
    by_page: dict[tuple[str, int], list] = {}
    for i in sorted(keep):
        d, n = chunks[i]
        by_page.setdefault((d["info"]["id"], d["chunks"][n]["page"]), []).append((d, n))
    records = []
    for (_, number), hits in by_page.items():
        doc, out, last = hits[0][0], [], None
        siblings = [n for n, c in enumerate(doc["chunks"]) if c["page"] == number]
        for _, n in hits:
            if n != (siblings[0] if last is None else last + 1):
                out.append("[...]")
            out.append(doc["chunks"][n]["text"])
            last = n
        if last != siblings[-1]:
            out.append("[...]")
        records.append(_record(doc, number, "\n".join(out)))
    return records, len(keep) == len(chunks)


def context_block(record: dict) -> str:
    note = f" {record['note']}" if record["note"] else ""
    return f"[{record['id']}] The user's document: {record['section_title']}, {record['place']}.{note}\n{record['text']}"
