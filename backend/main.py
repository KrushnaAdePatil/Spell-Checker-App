"""FastAPI web server for the real-time Spell Checker App."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend.dictionary import FrequencyDictionary
from backend.spellchecker import SpellCheckerEngine

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
FRONTEND_DIR = BASE_DIR / "frontend"
DICTIONARY_PATH = DATA_DIR / "frequency_dictionary_en_82_765.txt"
CUSTOM_DICTIONARY_PATH = DATA_DIR / "custom_dictionary.json"


class CheckRequest(BaseModel):
    text: str = Field(default="", max_length=100_000)
    max_suggestions: int = Field(default=5, ge=1, le=15)
    max_edit_distance: int = Field(default=2, ge=1, le=2)
    distance_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    ignore_uppercase: bool = True
    ignore_numbers: bool = True
    ignored_words: list[str] = Field(default_factory=list)


class CustomWordRequest(BaseModel):
    word: str = Field(min_length=1, max_length=64)


class AppState:
    dictionary: FrequencyDictionary
    engine: SpellCheckerEngine


state = AppState()


@asynccontextmanager
async def lifespan(_: FastAPI):
    state.dictionary = FrequencyDictionary(
        dictionary_path=DICTIONARY_PATH,
        custom_path=CUSTOM_DICTIONARY_PATH,
        max_edit_distance=2,
        prefix_length=12,
    )
    state.engine = SpellCheckerEngine(state.dictionary)
    yield


app = FastAPI(
    title="Spell Checker App",
    description="Real-time spell checking with Damerau-Levenshtein & frequency ranking.",
    version="1.0.0",
    lifespan=lifespan,
)

app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.get("/")
async def serve_index() -> FileResponse:
    """Serve the single-page Spell Checker web application."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
async def health_check() -> dict:
    """Return engine readiness and dictionary statistics."""
    return {
        "status": "ok",
        "dictionary_size": len(state.dictionary.frequencies),
        "custom_words_count": len(state.dictionary.custom_words),
    }


@app.post("/api/check")
async def check_passage(payload: CheckRequest) -> dict:
    """Check a text passage and return misspelled spans with ranked suggestions."""
    result = state.engine.check_passage(
        text=payload.text,
        max_suggestions=payload.max_suggestions,
        max_edit_distance=payload.max_edit_distance,
        distance_weight=payload.distance_weight,
        ignore_uppercase=payload.ignore_uppercase,
        ignore_numbers=payload.ignore_numbers,
        ignored_words=set(payload.ignored_words),
    )
    return asdict(result)


@app.get("/api/suggest")
async def suggest_word(
    word: str,
    max_suggestions: int = 8,
    max_edit_distance: int = 2,
    distance_weight: float = 0.65,
) -> dict:
    """Return similarity & frequency breakdown for a single word query."""
    cleaned = word.strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="Query word must not be empty.")
    is_valid = state.dictionary.contains(cleaned)
    suggestions = state.engine.suggest_word(
        word=cleaned,
        max_suggestions=max(1, min(max_suggestions, 15)),
        max_edit_distance=max(1, min(max_edit_distance, 2)),
        distance_weight=max(0.0, min(distance_weight, 1.0)),
    )
    return {
        "word": cleaned,
        "is_valid": is_valid,
        "suggestions": [asdict(item) for item in suggestions],
    }


@app.get("/api/dictionary/custom")
async def get_custom_words() -> dict:
    """List words saved in the user's custom dictionary."""
    return {"words": state.dictionary.list_custom_words()}


@app.post("/api/dictionary/custom")
async def add_custom_word(payload: CustomWordRequest) -> dict:
    """Add a word to the custom dictionary."""
    cleaned = payload.word.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise HTTPException(status_code=400, detail="Provide a single valid word.")
    added = state.dictionary.add_custom_word(cleaned)
    return {"added": added, "words": state.dictionary.list_custom_words()}


@app.delete("/api/dictionary/custom/{word}")
async def remove_custom_word(word: str) -> dict:
    """Remove a word from the custom dictionary."""
    removed = state.dictionary.remove_custom_word(word)
    return {"removed": removed, "words": state.dictionary.list_custom_words()}
