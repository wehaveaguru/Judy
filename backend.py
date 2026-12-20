"""Web server for JudyAI: the API and the frontend.

  .venv\\Scripts\\python.exe -m uvicorn backend:app --port 8000
  then open http://localhost:8000
"""
import json
import logging
import threading
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import agents
from config import PROJECT_DIR, STATUTES
from retrieval import kanoon
from retrieval.hybrid import hybrid_search
from retrieval.statutes import label, load_sections

log = logging.getLogger("uvicorn.error")
FRONTEND = PROJECT_DIR / "frontend"
_search_lock, _search_ready = threading.Lock(), threading.Event()


def prepare_search() -> None:
    """Load the search model once. Questions that arrive early wait for it."""
    with _search_lock:
        if not _search_ready.is_set():
            hybrid_search("consumer", STATUTES, k=1)
            _search_ready.set()


def _warm_up() -> None:
    try:
        prepare_search()
    except Exception:
        log.exception("Search is not ready. Run build_index.py.")


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm_up, daemon=True).start()
    yield


app = FastAPI(title="JudyAI", lifespan=lifespan)


class Question(BaseModel):
    qn: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    online: bool = False      # also search Indian Kanoon, which costs money


@lru_cache(maxsize=1)
def act_list() -> list[dict]:
    acts: dict[str, dict] = {}
    for r in load_sections().values():
        act = acts.setdefault(r["act_name"], {
            "id": r["id"].split("_")[0], "name": r["act_name"], "as_on": r["as_on"],
            "sections": []})
        act["sections"].append({
            "id": r["id"], "label": label(r), "title": r["section_title"],
            "chapter": r["chapter_name"], "status": r["status"]})
    return list(acts.values())


@app.get("/api/acts")
def get_acts():
    return act_list()


@app.get("/api/sections/{section_id}")
def get_section(section_id: str):
    record = load_sections().get(section_id)
    if record is None and (saved := kanoon.saved_document(section_id)):
        return saved
    if record is None:
        raise HTTPException(404, "That section isn't in the library.")
    return {**record, "label": label(record)}


@app.get("/api/online")
def get_online():
    return kanoon.status()


@app.post("/api/ask")
def ask(q: Question):
    """Streams one JSON object per line as the answer is researched."""
    def events():
        try:
            prepare_search()
            for event in agents.research(q.qn.strip(), online=q.online):
                yield json.dumps(event) + "\n"
        except Exception:
            # Details stay in the server log; they can include request contents.
            log.exception("Question failed")
            yield json.dumps({"type": "error"}) + "\n"
    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})


@app.post("/answer")
def receive_input(q: Question):
    prepare_search()
    return {"Answer": agents.answer_question(q.qn.strip())}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
