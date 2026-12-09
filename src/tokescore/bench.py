"""Dependency-free benchmark harness: a memory system against a no-memory baseline.

It runs repeatable memory tasks, reports the raw components separately
(task quality, tokens, cost, latency, context growth) and derives one gated
score, so savings can never compensate for broken recall.
"""

from __future__ import annotations

import argparse
import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Sequence

from .core import count_tokens

TOKEN_RE = re.compile(r"\w+", re.UNICODE)
SENTENCE = re.compile(r"[.!?]\s+|\n+")


def terms(text: str) -> set:
    """The casefolded word terms of a text."""
    return set(TOKEN_RE.findall((text or "").casefold()))


def quality(gold: Sequence[str], answer: str) -> float:
    """How much of the gold answer the system actually produced, 0..1.

    gold is a list of acceptable answers (any-of). Each is scored by the
    share of its terms present in the answer and the best one wins, so a
    paraphrase that keeps the key terms counts while an empty answer is 0.
    """
    answer_terms = terms(answer)
    if not gold:
        return 1.0
    best = 0.0
    for item in gold:
        item_terms = terms(item)
        if not item_terms:
            continue
        best = max(best, len(item_terms & answer_terms) / len(item_terms))
    return best


def extractive_adapter(task: dict, context: str) -> str:
    """A local, deterministic stand-in for a memory-enabled system.

    Picks the sentence of the context sharing the most terms with the
    question. No network, no model, no API key: the harness runs offline.
    """
    if not (context or "").strip():
        return ""
    question_terms = terms(task.get("question", ""))
    best_sentence = ""
    best_overlap = 0
    for sentence in SENTENCE.split(context):
        sentence = sentence.strip()
        if not sentence:
            continue
        overlap = len(question_terms & terms(sentence))
        if overlap > best_overlap:
            best_overlap = overlap
            best_sentence = sentence
    return best_sentence if best_overlap else ""


@dataclass
class TaskResult:
    id: str
    question: str
    answer: str
    quality: float
    input_tokens: int
    output_tokens: int
    context_tokens: int
    seconds: float
    passed: bool


@dataclass
class BenchResult:
    scenario: str
    system: str
    quality_gate: float
    tasks_n: int
    passed: bool
    score: float
    mean_quality: float
    input_tokens: int
    output_tokens: int
    context_tokens: int
    seconds: float
    cost_usd: float
    tasks: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def load_scenario(path) -> dict:
    """Read a scenario JSON file: a name plus tasks with question, gold, contexts."""
    data = json.loads(Path(path).read_text())
    if not isinstance(data, dict) or "tasks" not in data:
        raise ValueError("scenario must be an object with a tasks list")
    return data


def run_scenario(scenario, adapter: Callable[[dict, str], str], context_key: str = "context",
                 system: str = "default", quality_gate: float = 1.0,
                 price_in_usd: float = 0.0, price_out_usd: float = 0.0) -> BenchResult:
    """Run every task through one adapter and total the components.

    context_key names the field holding what the system is given this run,
    which is how the same tasks are measured with memory and without it.
    The score is the mean quality only when it clears the gate, else 0: a
    cheap run with weak recall scores nothing rather than something small.
    """
    rows = []
    for task in scenario.get("tasks", []):
        context = task.get(context_key, "")
        question = task.get("question", "")
        started = time.perf_counter()
        answer = adapter(task, context) or ""
        seconds = time.perf_counter() - started
        q = quality(task.get("gold", []), answer)
        rows.append(TaskResult(
            id=str(task.get("id", "")),
            question=question,
            answer=answer,
            quality=q,
            input_tokens=count_tokens(question) + count_tokens(context),
            output_tokens=count_tokens(answer),
            context_tokens=count_tokens(context),
            seconds=seconds,
            passed=q >= quality_gate,
        ))
    n = len(rows)
    mean_quality = (sum(r.quality for r in rows) / n) if n else 0.0
    input_tokens = sum(r.input_tokens for r in rows)
    output_tokens = sum(r.output_tokens for r in rows)
    context_tokens = sum(r.context_tokens for r in rows)
    seconds = sum(r.seconds for r in rows)
    cost = input_tokens / 1e6 * price_in_usd + output_tokens / 1e6 * price_out_usd
    passed = bool(n) and mean_quality >= quality_gate
    return BenchResult(
        scenario=str(scenario.get("name", "")),
        system=system,
        quality_gate=quality_gate,
        tasks_n=n,
        passed=passed,
        score=round(100.0 * mean_quality, 6) if passed else 0.0,
        mean_quality=round(mean_quality, 6),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        context_tokens=context_tokens,
        seconds=round(seconds, 6),
        cost_usd=round(cost, 9),
        tasks=rows,
    )


def compare(memory: BenchResult, baseline: BenchResult) -> dict:
    """The deltas a report should show next to the absolute numbers."""
    return {
        "quality_delta": round(memory.mean_quality - baseline.mean_quality, 6),
        "input_token_delta": memory.input_tokens - baseline.input_tokens,
        "output_token_delta": memory.output_tokens - baseline.output_tokens,
        "context_token_delta": memory.context_tokens - baseline.context_tokens,
        "seconds_delta": round(memory.seconds - baseline.seconds, 6),
        "cost_delta_usd": round(memory.cost_usd - baseline.cost_usd, 9),
        "gate_pass": memory.passed,
    }


def report(scenario, adapter=extractive_adapter, quality_gate=1.0,
           memory_key="memory", baseline_key="baseline",
           price_in_usd=0.0, price_out_usd=0.0) -> dict:
    """Run one scenario with memory and without it, and return both plus deltas."""
    memory = run_scenario(scenario, adapter, memory_key, "memory", quality_gate, price_in_usd, price_out_usd)
    baseline = run_scenario(scenario, adapter, baseline_key, "no-memory", quality_gate, price_in_usd, price_out_usd)
    return {"scenario": str(scenario.get("name", "")), "memory": memory.as_dict(),
            "baseline": baseline.as_dict(), "delta": compare(memory, baseline)}


def _print_report(rep: dict) -> None:
    mem = rep["memory"]
    base = rep["baseline"]
    delta = rep["delta"]
    print("scenario: " + rep["scenario"])
    print("task        memory_q  no_mem_q   delta")
    for m, b in zip(mem["tasks"], base["tasks"]):
        print("%-10s  %8.3f  %8.3f  %+7.3f" % (m["id"], m["quality"], b["quality"], m["quality"] - b["quality"]))
    print("mean quality      %8.3f  %8.3f  %+7.3f" % (mem["mean_quality"], base["mean_quality"], delta["quality_delta"]))
    print("input tokens      %8d  %8d  %+8d" % (mem["input_tokens"], base["input_tokens"], delta["input_token_delta"]))
    print("output tokens     %8d  %8d  %+8d" % (mem["output_tokens"], base["output_tokens"], delta["output_token_delta"]))
    print("context tokens    %8d  %8d  %+8d" % (mem["context_tokens"], base["context_tokens"], delta["context_token_delta"]))
    print("seconds           %8.4f  %8.4f  %+8.4f" % (mem["seconds"], base["seconds"], delta["seconds_delta"]))
    print("cost usd          %8.6f  %8.6f  %+8.6f" % (mem["cost_usd"], base["cost_usd"], delta["cost_delta_usd"]))
    print("gate %.2f         %8s  %8s  %8s" % (mem["quality_gate"], "PASS" if mem["passed"] else "FAIL",
                                               "PASS" if base["passed"] else "FAIL", delta["gate_pass"]))
    print("gated score       %8.3f  %8.3f" % (mem["score"], base["score"]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="tokescore.bench",
        description="Score a memory system against a no-memory baseline on repeatable tasks.")
    parser.add_argument("scenario", help="scenario JSON file")
    parser.add_argument("--memory-context", default="memory", help="field holding the memory-system context")
    parser.add_argument("--baseline-context", default="baseline", help="field holding the no-memory context")
    parser.add_argument("--gate", type=float, default=1.0, help="mean quality a run must reach to score anything")
    parser.add_argument("--price-in", type=float, default=0.0, help="USD per 1M input tokens, for the cost column")
    parser.add_argument("--price-out", type=float, default=0.0, help="USD per 1M output tokens, for the cost column")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = parser.parse_args(argv)
    scenario = load_scenario(args.scenario)
    rep = report(scenario, extractive_adapter, args.gate, args.memory_context,
                 args.baseline_context, args.price_in, args.price_out)
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        _print_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
