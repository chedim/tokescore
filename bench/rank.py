#!/usr/bin/env python3
"""Rank the committed bench outputs into one markdown table.

Reads every bench/*.json -- each a `tokescore.bench --json` dump -- and prints
the table README.md carries under "Rankings". The table is derived, not typed:
regenerate with `python3 bench/rank.py` after any new run, so a hand-edited row
cannot survive a re-run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

BENCH = Path(__file__).resolve().parent


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def row(rep: dict, arm: str) -> dict:
    a = rep[arm]
    return {
        "arm": arm,
        "quality": a["mean_quality"],
        "score": a["score"],
        "passed": a["passed"],
        "in": a["input_tokens"],
        "out": a["output_tokens"],
        "ctx": a["context_tokens"],
        "sec": a["seconds"],
        "tfact": a.get("time_factor", 1.0),
        "tscore": a.get("time_score", a["score"]),
    }


def runner_name(path: Path, rep: dict) -> str:
    """Name the RUNNER the row scored -- the seat/adapter, never the model.

    tokescore scores a seat, not a model: the column is who answered (the
    adapter the run was pointed at), so a row is comparable to another row
    with the same seat and a different memory, not to a different model.
    """
    scenario = rep.get("scenario", path.stem)
    prov = rep.get("_provenance") or {}
    runner = prov.get("runner") or prov.get("adapter")
    return scenario if not runner else f"{scenario} / {runner}"


def main(argv=None) -> int:
    files = sorted(BENCH.glob("*.json"))
    if not files:
        print("no bench/*.json yet: run a bench with --json > bench/<name>.json", file=sys.stderr)
        return 2
    print("| runner | arm | quality | score | gate | in | out | ctx | sec | tfact | tscore |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for path in files:
        rep = load(path)
        if "memory" not in rep or "baseline" not in rep:
            continue
        name = runner_name(path, rep)
        for arm in ("memory", "baseline"):
            r = row(rep, arm)
            gate = "PASS" if r["passed"] else "fail"
            print("| {name} | {arm} | {quality:.3f} | {score:.1f} | {gate} | "
                  "{in} | {out} | {ctx} | {sec:.1f} | {tfact:.2f} | {tscore:.1f} |"
                  .format(name=name, gate=gate, **r))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
