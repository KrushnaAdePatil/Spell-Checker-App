"""Core spell checker engine orchestrating tokenization, lookup, and ranking."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass

from backend.dictionary import FrequencyDictionary
from backend.metrics import CandidateScore, match_casing, score_candidate
from backend.tokenizer import tokenize_passage


@dataclass(frozen=True)
class MisspelledIssue:
    """A single detected spelling mistake in a text passage."""

    word: str
    normalized: str
    start: int
    end: int
    suggestions: list[dict]


@dataclass(frozen=True)
class SpellCheckResult:
    """Full spell-checking report for a passage."""

    issues: list[dict]
    total_words: int
    misspelled_count: int
    unique_misspelled_count: int
    accuracy_percent: float
    elapsed_ms: float


class SpellCheckerEngine:
    """Detects spelling errors and ranks candidate replacements by similarity & frequency."""

    def __init__(self, dictionary: FrequencyDictionary) -> None:
        self.dictionary = dictionary

    def suggest_word(
        self,
        word: str,
        max_suggestions: int = 5,
        max_edit_distance: int = 2,
        distance_weight: float = 0.65,
    ) -> list[CandidateScore]:
        """Return ranked candidate replacements with similarity and frequency metrics."""
        normalized = word.replace("’", "'").strip()
        if not normalized:
            return []

        raw_candidates = self.dictionary.lookup_candidates(
            normalized, max_edit_distance=max_edit_distance
        )

        # Exclude exact self-match if present
        lower_query = normalized.lower()
        scored: list[CandidateScore] = []
        for candidate, dist in raw_candidates:
            if candidate == lower_query:
                continue
            freq = self.dictionary.get_frequency(candidate)
            score = score_candidate(
                query=normalized,
                candidate=match_casing(word, candidate),
                frequency=freq,
                max_frequency=self.dictionary.max_frequency,
                distance_weight=distance_weight,
                edit_distance=dist,
            )
            scored.append(score)

        scored.sort(
            key=lambda item: (
                -item.combined_score,
                item.edit_distance,
                -item.frequency,
                item.word.lower(),
            )
        )
        return scored[:max_suggestions]

    def check_passage(
        self,
        text: str,
        max_suggestions: int = 5,
        max_edit_distance: int = 2,
        distance_weight: float = 0.65,
        ignore_uppercase: bool = True,
        ignore_numbers: bool = True,
        ignored_words: set[str] | None = None,
    ) -> SpellCheckResult:
        """Analyze a text passage and return all misspelled spans with ranked suggestions."""
        t0 = time.perf_counter()
        ignored = {w.strip().lower() for w in (ignored_words or set()) if w.strip()}

        tokens, total_words = tokenize_passage(
            text=text,
            ignore_uppercase=ignore_uppercase,
            ignore_numbers=ignore_numbers,
            dictionary_contains=self.dictionary.contains,
        )

        suggestion_cache: dict[str, list[CandidateScore]] = {}
        issues: list[dict] = []
        unique_misspelled: set[str] = set()

        for token in tokens:
            lower_norm = token.normalized.lower()
            if lower_norm in ignored:
                continue
            if self.dictionary.contains(lower_norm):
                continue

            unique_misspelled.add(lower_norm)
            if lower_norm not in suggestion_cache:
                suggestion_cache[lower_norm] = self.suggest_word(
                    word=token.normalized,
                    max_suggestions=max_suggestions,
                    max_edit_distance=max_edit_distance,
                    distance_weight=distance_weight,
                )

            # Re-apply this specific token's casing (e.g. capitalized vs lowercase occurrence).
            ranked = [
                {
                    **asdict(item),
                    "word": match_casing(token.text, item.word),
                }
                for item in suggestion_cache[lower_norm]
            ]

            issues.append(
                asdict(
                    MisspelledIssue(
                        word=token.text,
                        normalized=token.normalized,
                        start=token.start,
                        end=token.end,
                        suggestions=ranked,
                    )
                )
            )

        misspelled_count = len(issues)
        accuracy = (
            100.0
            if total_words == 0
            else round(max(0.0, (total_words - misspelled_count) / total_words) * 100.0, 1)
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        return SpellCheckResult(
            issues=issues,
            total_words=total_words,
            misspelled_count=misspelled_count,
            unique_misspelled_count=len(unique_misspelled),
            accuracy_percent=accuracy,
            elapsed_ms=elapsed_ms,
        )
