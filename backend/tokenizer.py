"""Offset-preserving passage tokenizer for real-time spell checking."""

from __future__ import annotations

import re
from dataclasses import dataclass

# Matches URLs, email addresses, or word-like tokens (including contractions/hyphens/digits).
_TOKEN_PATTERN = re.compile(
    r"https?://[^\s<>\"']+"
    r"|www\.[^\s<>\"']+"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"|[A-Za-z0-9]+(?:[-'’][A-Za-z0-9]+)*"
)


@dataclass(frozen=True)
class WordToken:
    """A checkable word token with exact character offsets in the source passage."""

    text: str
    normalized: str
    start: int
    end: int


def _is_url_or_email(raw: str) -> bool:
    lower = raw.lower()
    return (
        lower.startswith("http://")
        or lower.startswith("https://")
        or lower.startswith("www.")
        or "@" in raw
    )


def tokenize_passage(
    text: str,
    ignore_uppercase: bool = True,
    ignore_numbers: bool = True,
    dictionary_contains=None,
) -> tuple[list[WordToken], int]:
    """Extract checkable word tokens and total word count from `text`.

    Hyphenated words (e.g. `real-time`) are kept whole if recognized by
    `dictionary_contains`, otherwise split into sub-tokens so only the
    misspelled segment is highlighted.
    """
    tokens: list[WordToken] = []
    total_words = 0

    for match in _TOKEN_PATTERN.finditer(text):
        raw = match.group(0)
        start = match.start()
        end = match.end()

        if _is_url_or_email(raw):
            continue

        has_digit = any(ch.isdigit() for ch in raw)
        if has_digit:
            if not ignore_numbers and any(ch.isalpha() for ch in raw):
                total_words += 1
                tokens.append(
                    WordToken(
                        text=raw,
                        normalized=raw.replace("’", "'"),
                        start=start,
                        end=end,
                    )
                )
            continue

        # Handle hyphenated words: keep whole if dictionary recognizes it, else check parts.
        if "-" in raw:
            normalized_whole = raw.replace("’", "'")
            if dictionary_contains and dictionary_contains(normalized_whole):
                total_words += 1
                continue

            offset = start
            for part in raw.split("-"):
                part_end = offset + len(part)
                if part and any(ch.isalpha() for ch in part):
                    total_words += 1
                    if not (ignore_uppercase and len(part) >= 2 and part.isupper()):
                        tokens.append(
                            WordToken(
                                text=part,
                                normalized=part.replace("’", "'"),
                                start=offset,
                                end=part_end,
                            )
                        )
                offset = part_end + 1
            continue

        if not any(ch.isalpha() for ch in raw):
            continue

        total_words += 1

        if ignore_uppercase and len(raw) >= 2 and raw.isupper():
            continue

        tokens.append(
            WordToken(
                text=raw,
                normalized=raw.replace("’", "'"),
                start=start,
                end=end,
            )
        )

    return tokens, total_words
