"""Dependency-free token counting, lexical recall, and compression scoring."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass
from typing import Any

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


@dataclass(frozen=True)
class Score:
    """A tokescore result and its transparent intermediate measurements."""

    score: float
    original_tokens: int
    candidate_tokens: int
    tokens_saved: int
    compression_ratio: float
    lexical_recall: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def count_tokens(text: str) -> int:
    """Count deterministic Unicode word tokens (not model-specific BPE tokens)."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return len(_TOKEN_RE.findall(text))


def lexical_recall(original: str, candidate: str) -> float:
    """Return how many original word occurrences survive in the candidate.

    Matching is case-insensitive, ignores punctuation, and respects repeated
    words through multiset (bag-of-words) counts. An empty original has recall
    1.0 because there are no original words to preserve.
    """
    if not isinstance(original, str) or not isinstance(candidate, str):
        raise TypeError("original and candidate must be strings")
    original_words = _TOKEN_RE.findall(original.casefold())
    if not original_words:
        return 1.0
    remaining: dict[str, int] = {}
    for word in original_words:
        remaining[word] = remaining.get(word, 0) + 1
    retained = 0
    for word in _TOKEN_RE.findall(candidate.casefold()):
        if remaining.get(word, 0):
            remaining[word] -= 1
            retained += 1
    return retained / len(original_words)


def score(original: str, candidate: str) -> Score:
    """Score a candidate on [0, 100]: savings multiplied by lexical recall.

    No savings, expansion, an empty original, or a zero-token non-empty
    candidate yields zero. Extra candidate words reduce savings but do not
    inflate lexical recall.
    """
    original_count = count_tokens(original)
    candidate_count = count_tokens(candidate)
    if original_count == 0:
        ratio = 0.0
        recall = lexical_recall(original, candidate)
    else:
        ratio = max(0.0, 1.0 - candidate_count / original_count)
        recall = lexical_recall(original, candidate) if candidate_count else 0.0
    value = 100.0 * ratio * recall
    # Eliminate insignificant floating-point artifacts in serialized results.
    value = 0.0 if math.isclose(value, 0.0, abs_tol=1e-12) else value
    return Score(
        score=round(value, 6),
        original_tokens=original_count,
        candidate_tokens=candidate_count,
        tokens_saved=max(0, original_count - candidate_count),
        compression_ratio=round(ratio, 6),
        lexical_recall=round(recall, 6),
    )
