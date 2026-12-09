"""tokescore scores an AI runner: delivered quality against spent resources."""

from .runner import DEFAULT_GATE, RunnerScore, count_tokens, gate, quality, score_runner

__all__ = [
    "DEFAULT_GATE",
    "RunnerScore",
    "count_tokens",
    "gate",
    "quality",
    "score_runner",
]

__version__ = "0.1.0"
