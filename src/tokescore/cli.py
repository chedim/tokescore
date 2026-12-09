"""Command-line interface for tokescore."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .core import score


def _text(value: str | None, path: str | None, label: str) -> str:
    if value is not None and path is not None:
        raise ValueError(f"use either --{label} or --{label}-file, not both")
    if value is not None:
        return value
    if path is not None:
        if path == "-":
            return sys.stdin.read()
        try:
            return Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise ValueError(f"cannot read {label} file: {exc}") from exc
    raise ValueError(f"provide --{label} or --{label}-file")


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(
        prog="tokescore",
        description="Score compression savings with lexical-fidelity recall.",
    )
    result.add_argument("--version", action="version", version=__version__)
    result.add_argument("--original", help="original text")
    result.add_argument("--candidate", help="candidate compressed text")
    result.add_argument("--original-file", help="UTF-8 file, or - for stdin")
    result.add_argument("--candidate-file", help="UTF-8 file, or - for stdin")
    result.add_argument("--json", action="store_true", help="emit JSON metrics")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.original_file == "-" and args.candidate_file == "-":
        print("tokescore: error: only one input can use stdin", file=sys.stderr)
        return 2
    try:
        original = _text(args.original, args.original_file, "original")
        candidate = _text(args.candidate, args.candidate_file, "candidate")
    except ValueError as exc:
        print(f"tokescore: error: {exc}", file=sys.stderr)
        return 2
    result = score(original, candidate)
    if args.json:
        print(json.dumps(result.as_dict(), ensure_ascii=False, sort_keys=True))
    else:
        print(f"score: {result.score:.2f}/100")
        print(f"tokens: {result.original_tokens} -> {result.candidate_tokens}")
        print(f"saved: {result.tokens_saved} ({result.compression_ratio:.1%})")
        print(f"lexical recall: {result.lexical_recall:.1%}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
