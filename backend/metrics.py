"""Word similarity metrics and candidate ranking algorithms."""

from __future__ import annotations

import math
from dataclasses import dataclass


def levenshtein_distance(source: str, target: str) -> int:
    """Compute classic Levenshtein edit distance (insert, delete, substitute)."""
    if source == target:
        return 0
    if not source:
        return len(target)
    if not target:
        return len(source)

    if len(source) < len(target):
        source, target = target, source

    previous_row = list(range(len(target) + 1))
    for i, s_char in enumerate(source, start=1):
        current_row = [i]
        for j, t_char in enumerate(target, start=1):
            insert_cost = current_row[j - 1] + 1
            delete_cost = previous_row[j] + 1
            replace_cost = previous_row[j - 1] + (0 if s_char == t_char else 1)
            current_row.append(min(insert_cost, delete_cost, replace_cost))
        previous_row = current_row

    return previous_row[-1]


def damerau_levenshtein_distance(source: str, target: str) -> int:
    """Compute Optimal String Alignment (restricted Damerau-Levenshtein) distance.

    Counts insertions, deletions, substitutions, and adjacent transpositions
    each as cost 1.
    """
    if source == target:
        return 0
    len_s = len(source)
    len_t = len(target)
    if len_s == 0:
        return len_t
    if len_t == 0:
        return len_s

    dp = [[0] * (len_t + 1) for _ in range(len_s + 1)]
    for i in range(len_s + 1):
        dp[i][0] = i
    for j in range(len_t + 1):
        dp[0][j] = j

    for i in range(1, len_s + 1):
        s_char = source[i - 1]
        for j in range(1, len_t + 1):
            t_char = target[j - 1]
            cost = 0 if s_char == t_char else 1
            best = min(
                dp[i - 1][j] + 1,       # deletion
                dp[i][j - 1] + 1,       # insertion
                dp[i - 1][j - 1] + cost # substitution
            )
            if (
                i > 1
                and j > 1
                and s_char == target[j - 2]
                and source[i - 2] == t_char
            ):
                best = min(best, dp[i - 2][j - 2] + 1)  # transposition
            dp[i][j] = best

    return dp[len_s][len_t]


def normalized_similarity(distance: int, len_a: int, len_b: int) -> float:
    """Return normalized similarity in [0.0, 1.0] based on edit distance."""
    max_len = max(len_a, len_b, 1)
    return max(0.0, min(1.0, 1.0 - (distance / max_len)))


def jaro_winkler_similarity(source: str, target: str, prefix_scale: float = 0.1) -> float:
    """Compute Jaro-Winkler similarity in [0.0, 1.0] favoring matching prefixes."""
    if source == target:
        return 1.0
    len_s = len(source)
    len_t = len(target)
    if len_s == 0 or len_t == 0:
        return 0.0

    match_distance = max(len_s, len_t) // 2 - 1
    if match_distance < 0:
        match_distance = 0

    s_matches = [False] * len_s
    t_matches = [False] * len_t
    matches = 0

    for i in range(len_s):
        start = max(0, i - match_distance)
        end = min(i + match_distance + 1, len_t)
        for j in range(start, end):
            if t_matches[j] or source[i] != target[j]:
                continue
            s_matches[i] = True
            t_matches[j] = True
            matches += 1
            break

    if matches == 0:
        return 0.0

    transpositions = 0
    k = 0
    for i in range(len_s):
        if not s_matches[i]:
            continue
        while not t_matches[k]:
            k += 1
        if source[i] != target[k]:
            transpositions += 1
        k += 1

    jaro = (
        (matches / len_s)
        + (matches / len_t)
        + ((matches - transpositions / 2.0) / matches)
    ) / 3.0

    prefix = 0
    for s_char, t_char in zip(source[:4], target[:4]):
        if s_char == t_char:
            prefix += 1
        else:
            break

    return jaro + prefix * prefix_scale * (1.0 - jaro)


def frequency_score(frequency: int, max_frequency: int) -> float:
    """Compute normalized log-frequency score in [0.0, 1.0]."""
    if frequency <= 0 or max_frequency <= 0:
        return 0.0
    return min(1.0, math.log10(frequency + 1) / math.log10(max_frequency + 1))


@dataclass(frozen=True)
class CandidateScore:
    """Detailed similarity and ranking metrics for a candidate replacement word."""

    word: str
    edit_distance: int
    levenshtein_distance: int
    similarity_score: float
    jaro_winkler: float
    frequency: int
    frequency_score: float
    combined_score: float


def score_candidate(
    query: str,
    candidate: str,
    frequency: int,
    max_frequency: int,
    distance_weight: float = 0.65,
    edit_distance: int | None = None,
) -> CandidateScore:
    """Score and characterize a single correction candidate against the query."""
    q_lower = query.lower()
    c_lower = candidate.lower()

    damerau_dist = (
        edit_distance
        if edit_distance is not None
        else damerau_levenshtein_distance(q_lower, c_lower)
    )
    lev_dist = levenshtein_distance(q_lower, c_lower)
    sim_score = normalized_similarity(damerau_dist, len(q_lower), len(c_lower))
    jw_score = jaro_winkler_similarity(q_lower, c_lower)
    freq_score = frequency_score(frequency, max_frequency)

    clamped_weight = max(0.0, min(1.0, distance_weight))
    freq_weight = 1.0 - clamped_weight

    # Blend normalized character similarity with a distance-tier decay so closer
    # edit distances cleanly outrank distant candidates while preserving nuance.
    distance_factor = 0.65 * sim_score + 0.35 * (1.0 / (1.0 + damerau_dist))
    combined = (
        clamped_weight * distance_factor
        + freq_weight * freq_score
        + 0.05 * jw_score
    )
    combined = max(0.0, min(1.0, combined / 1.05))

    return CandidateScore(
        word=candidate,
        edit_distance=damerau_dist,
        levenshtein_distance=lev_dist,
        similarity_score=round(sim_score, 4),
        jaro_winkler=round(jw_score, 4),
        frequency=frequency,
        frequency_score=round(freq_score, 4),
        combined_score=round(combined, 4),
    )


def match_casing(original: str, replacement: str) -> str:
    """Apply the original token's casing pattern to the suggested replacement."""
    if not original or not replacement:
        return replacement
    if original.isupper() and len(original) > 1:
        return replacement.upper()
    if original[0].isupper() and original[1:].islower():
        return replacement[0].upper() + replacement[1:]
    if original[0].isupper() and len(original) == 1:
        return replacement.upper()
    return replacement
