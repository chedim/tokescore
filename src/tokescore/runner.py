"""Score a runner: delivered answer quality against the resources it spent.

A runner is a persistent agent that answers one turn at a time with a memory
behind it. Quality sits behind a gate, so a cheap answer that loses the point
scores nothing rather than something small. Token counts, seconds and cost are
reported beside the score and never folded into it: trading quality for tokens
is the failure mode being measured, not a discount.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, Sequence

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)

DEFAULT_GATE = 1.0
"""Mean quality a run must reach to score anything. Full answer by default."""


def count_tokens(text: str) -> int:
    """Count deterministic Unicode word tokens (not model-specific BPE tokens)."""
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    return len(_TOKEN_RE.findall(text))


def terms(text: str) -> set:
    """The casefolded word terms of a text."""
    return set(_TOKEN_RE.findall((text or "").casefold()))


def quality(gold: Sequence[str], answer: str) -> float:
    """How much of the best acceptable answer this answer actually delivered.

    gold is any-of: each item is scored by the share of its terms present in
    the answer and the best item wins, so a paraphrase keeping the key terms
    counts while an empty answer earns 0.0.
    """
    if not gold:
        return 1.0
    answer_terms = terms(answer)
    best = 0.0
    for item in gold:
        item_terms = terms(item)
        if not item_terms:
            continue
        best = max(best, len(item_terms & answer_terms) / len(item_terms))
    return best


def gate(mean_quality: float, threshold: float = DEFAULT_GATE) -> bool:
    """Whether a run cleared the quality gate and is allowed to score."""
    return mean_quality >= threshold


@dataclass(frozen=True)
class RunnerScore:
    """The score plus every component that produced it, none of them folded in."""

    score: float
    passed: bool
    gate: float
    quality: float
    input_tokens: int
    output_tokens: int
    context_tokens: int
    seconds: float
    cost_usd: float

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def score_runner(gold: Sequence[str], answer: str, input_tokens: int = 0,
               output_tokens: int = 0, context_tokens: int = 0, seconds: float = 0.0,
               gate_threshold: float = DEFAULT_GATE, price_in_usd: float = 0.0,
               price_out_usd: float = 0.0) -> RunnerScore:
    """Score one runner answer: quality behind the gate, resources beside it.

    score is 100 * quality when quality clears the gate, else exactly 0.0.
    """
    q = quality(gold, answer)
    passed = gate(q, gate_threshold)
    cost = input_tokens / 1e6 * price_in_usd + output_tokens / 1e6 * price_out_usd
    return RunnerScore(
        score=round(100.0 * q, 6) if passed else 0.0,
        passed=passed,
        gate=round(float(gate_threshold), 6),
        quality=round(q, 6),
        input_tokens=int(input_tokens),
        output_tokens=int(output_tokens),
        context_tokens=int(context_tokens),
        seconds=round(float(seconds), 6),
        cost_usd=round(cost, 9),
    )
