"""Frequency dictionary and SymSpell-style delete index for fast candidate lookup."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

from backend.metrics import damerau_levenshtein_distance

SUPPLEMENTAL_WORDS: dict[str, int] = {
    "levenshtein": 250000,
    "damerau": 150000,
    "symspell": 100000,
    "fastapi": 350000,
    "pydantic": 250000,
    "typescript": 600000,
    "javascript": 25766226,
    "frontend": 500000,
    "backend": 500000,
    "spellcheck": 250000,
    "spellchecker": 250000,
    "tokenizer": 200000,
    "autocomplete": 300000,
    "microservice": 250000,
    "microservices": 250000,
    "refactoring": 350000,
    "workflow": 900000,
    "workflows": 500000,
}


def _generate_deletes(word: str, max_distance: int) -> set[str]:
    """Return all strings formed by deleting up to `max_distance` chars from `word`."""
    deletes: set[str] = set()
    frontier: set[str] = {word}
    for _ in range(max_distance):
        next_frontier: set[str] = set()
        for item in frontier:
            if len(item) <= 1:
                continue
            for idx in range(len(item)):
                deleted = item[:idx] + item[idx + 1 :]
                if deleted not in deletes:
                    deletes.add(deleted)
                    next_frontier.add(deleted)
        frontier = next_frontier
        if not frontier:
            break
    return deletes


class FrequencyDictionary:
    """English frequency dictionary with SymSpell delete-neighborhood indexing."""

    def __init__(
        self,
        dictionary_path: str | Path,
        custom_path: str | Path | None = None,
        max_edit_distance: int = 2,
        prefix_length: int = 12,
        include_supplemental: bool = True,
    ) -> None:
        self.dictionary_path = Path(dictionary_path)
        self.custom_path = Path(custom_path) if custom_path else None
        self.max_edit_distance = max_edit_distance
        self.prefix_length = prefix_length

        self.frequencies: dict[str, int] = {}
        self._base_words: set[str] = set()
        self.custom_words: set[str] = set()
        self.max_frequency: int = 1

        self._word_list: list[str] = []
        self._deletes: dict[str, list[int]] = defaultdict(list)

        self._load_base_dictionary(include_supplemental=include_supplemental)
        self._load_custom_dictionary()

    @classmethod
    def from_word_freqs(
        cls,
        word_freqs: dict[str, int],
        max_edit_distance: int = 2,
        prefix_length: int = 12,
    ) -> "FrequencyDictionary":
        """Construct an in-memory dictionary directly from a word->frequency mapping."""
        instance = cls.__new__(cls)
        instance.dictionary_path = Path("<in-memory>")
        instance.custom_path = None
        instance.max_edit_distance = max_edit_distance
        instance.prefix_length = prefix_length
        instance.frequencies = {k.lower(): int(v) for k, v in word_freqs.items() if k}
        instance._base_words = set(instance.frequencies.keys())
        instance.custom_words = set()
        instance.max_frequency = max(instance.frequencies.values(), default=1)
        instance._word_list = []
        instance._deletes = defaultdict(list)
        for word in instance.frequencies:
            instance._index_word(word)
        return instance

    def _load_base_dictionary(self, include_supplemental: bool) -> None:
        if self.dictionary_path.exists():
            with self.dictionary_path.open("r", encoding="utf-8-sig") as handle:
                for line in handle:
                    parts = line.strip().split()
                    if len(parts) < 2:
                        continue
                    word = parts[0].lower()
                    try:
                        freq = int(parts[1])
                    except ValueError:
                        continue
                    if word and freq > 0:
                        self.frequencies[word] = max(self.frequencies.get(word, 0), freq)

        if include_supplemental:
            for word, freq in SUPPLEMENTAL_WORDS.items():
                self.frequencies.setdefault(word, freq)

        self._base_words = set(self.frequencies.keys())
        self.max_frequency = max(self.frequencies.values(), default=1)
        for word in self.frequencies:
            self._index_word(word)

    def _load_custom_dictionary(self) -> None:
        if not self.custom_path or not self.custom_path.exists():
            return
        try:
            data = json.loads(self.custom_path.read_text(encoding="utf-8"))
            words = data.get("words", []) if isinstance(data, dict) else []
            for raw in words:
                word = str(raw).strip().lower()
                if word:
                    self._add_word_internal(word, persist=False)
        except (OSError, json.JSONDecodeError):
            pass

    def _save_custom_dictionary(self) -> None:
        if not self.custom_path:
            return
        self.custom_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"words": sorted(self.custom_words)}
        self.custom_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _index_word(self, word: str) -> None:
        word_id = len(self._word_list)
        self._word_list.append(word)
        prefix = word[: self.prefix_length] if len(word) > self.prefix_length else word
        self._deletes[prefix].append(word_id)
        for deleted in _generate_deletes(prefix, self.max_edit_distance):
            self._deletes[deleted].append(word_id)

    def _add_word_internal(self, word: str, persist: bool = True) -> bool:
        normalized = word.strip().lower()
        if not normalized:
            return False
        already_custom = normalized in self.custom_words
        self.custom_words.add(normalized)
        if normalized not in self.frequencies:
            # Give custom words a sensible mid-high frequency so they appear in suggestions.
            self.frequencies[normalized] = 1_000_000
            self._index_word(normalized)
        if persist and not already_custom:
            self._save_custom_dictionary()
        return not already_custom

    def add_custom_word(self, word: str) -> bool:
        """Add a word to the user's custom dictionary and persist it."""
        return self._add_word_internal(word, persist=True)

    def remove_custom_word(self, word: str) -> bool:
        """Remove a word from the custom dictionary (if present)."""
        normalized = word.strip().lower()
        if normalized not in self.custom_words:
            return False
        self.custom_words.remove(normalized)
        if normalized not in self._base_words:
            self.frequencies.pop(normalized, None)
        self._save_custom_dictionary()
        return True

    def list_custom_words(self) -> list[str]:
        """Return sorted custom dictionary words."""
        return sorted(self.custom_words)

    def contains(self, word: str) -> bool:
        """Check whether the lowercase word (or possessive stem) is valid."""
        lower = word.lower()
        if lower in self.frequencies or lower in self.custom_words:
            return True
        if lower.endswith("'s") and len(lower) > 2:
            stem = lower[:-2]
            return stem in self.frequencies or stem in self.custom_words
        return False

    def get_frequency(self, word: str) -> int:
        """Return corpus frequency for a word, or 0 if unknown."""
        return self.frequencies.get(word.lower(), 0)

    def lookup_candidates(
        self, query: str, max_edit_distance: int | None = None
    ) -> list[tuple[str, int]]:
        """Find candidate words within `max_edit_distance` using SymSpell deletes.

        Returns a list of `(word, damerau_levenshtein_distance)` pairs.
        """
        q_lower = query.lower()
        if not q_lower:
            return []

        max_dist = (
            self.max_edit_distance
            if max_edit_distance is None
            else min(max_edit_distance, self.max_edit_distance)
        )

        # Very short 1-char typos still benefit from checking edit distance <= max_dist.
        q_prefix = q_lower[: self.prefix_length] if len(q_lower) > self.prefix_length else q_lower
        probe_keys = {q_prefix}
        if max_dist > 0:
            probe_keys.update(_generate_deletes(q_prefix, max_dist))

        seen_ids: set[int] = set()
        results: list[tuple[str, int]] = []
        q_len = len(q_lower)

        for key in probe_keys:
            bucket = self._deletes.get(key)
            if not bucket:
                continue
            for word_id in bucket:
                if word_id in seen_ids:
                    continue
                seen_ids.add(word_id)
                candidate = self._word_list[word_id]
                if candidate not in self.frequencies:
                    continue
                if abs(len(candidate) - q_len) > max_dist:
                    continue
                dist = damerau_levenshtein_distance(q_lower, candidate)
                if dist <= max_dist:
                    results.append((candidate, dist))

        # Fallback for long words (> prefix_length) if prefix truncation missed an edit.
        if not results and len(q_lower) > self.prefix_length:
            for candidate in self.frequencies:
                if abs(len(candidate) - q_len) <= max_dist:
                    dist = damerau_levenshtein_distance(q_lower, candidate)
                    if dist <= max_dist:
                        results.append((candidate, dist))

        return results
