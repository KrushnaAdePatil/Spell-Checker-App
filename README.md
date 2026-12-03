# LexiCheck — Real-Time Spell Checker App

A real-time spell checking web application built with **FastAPI**, **SymSpell-style delete indexing**, **Damerau-Levenshtein & Levenshtein edit distances**, and an **82,834-word English frequency dictionary**.

## Features

- **Real-Time Mistake Highlighting**: Synchronized editor overlay underlines misspelled words as you type, ignoring URLs, emails, numbers, and acronyms (configurable).
- **Similarity & Distance Metrics**: Computes Damerau-Levenshtein distance (capturing transpositions like `teh` → `the`), classic Levenshtein distance, normalized character similarity, Jaro-Winkler similarity, and corpus log-frequency scores.
- **Ranked Replacement Suggestions**: Combines edit distance similarity and word frequency with an adjustable ranking weight slider, preserving original word casing.
- **Interactive Productivity Tools**: Click any underlined word for an inline suggestion popover, apply one-click "Fix All Top Matches" with Undo support, inspect metrics in the **Similarity Lab**, and manage a persistent custom dictionary.

## Project Structure

- [backend/metrics.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/backend/metrics.py) — Levenshtein, Damerau-Levenshtein, Jaro-Winkler, and candidate ranking logic
- [backend/dictionary.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/backend/dictionary.py) — Frequency dictionary loader, SymSpell delete index, and custom dictionary persistence
- [backend/tokenizer.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/backend/tokenizer.py) — Offset-preserving passage tokenizer (URLs, emails, contractions, hyphens, acronyms)
- [backend/spellchecker.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/backend/spellchecker.py) — Passage checking and candidate ranking orchestrator
- [backend/main.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/backend/main.py) — FastAPI REST endpoints and static UI server
- [frontend/](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/frontend/index.html) — Real-time highlighted editor, inline popover, and Similarity Lab UI
- [tests/test_spellchecker.py](file:///d:/Personal%20Use/Projects/Spell%20Checker%20App/tests/test_spellchecker.py) — Unit and FastAPI integration tests

## Running Locally

```powershell
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000` in your browser.

## Running Tests

```powershell
python -m unittest discover -s tests -v
```
