"""Score text compression while guarding lexical fidelity."""

from .core import Score, count_tokens, lexical_recall, score

__all__ = ["Score", "count_tokens", "lexical_recall", "score"]
__version__ = "0.1.0"
