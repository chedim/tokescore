"""Benchmark a runner against a no-memory baseline.

One scenario, run twice: with the runner's memory context and without it. Every
component is reported beside the score and never folded into it, and the score
is quality behind a gate -- so a cheap run with weak recall scores nothing.

Seconds are first-class but second-class-scored: a run carries its own wall-clock
time (harness latency is part of what a runner costs), and two runs of equal
quality are compared on time through an optional per-scenario budget. Time never
opens or closes the quality gate -- a fast wrong answer is still zero.
"""

from __future__ import annotations

import argparse
import importlib
import json
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .runner import count_tokens, quality, terms

SENTENCE = re.compile(r"[.!?]\s+|\n+")


def extractive_adapter(task: dict, context: str) -> str:
    """A local, deterministic stand-in for a runner with memory.

    Picks the context sentence sharing the most terms with the question. No
    network, no model, no API key: a run is reproducible offline.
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
    passed: bool
    input_tokens: int
    output_tokens: int
    context_tokens: int
    seconds: float
    seconds_budget_s: float = 0.0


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
    seconds_budget_s: float = 0.0
    time_factor: float = 1.0
    time_score: float = 0.0
    cost_usd: float = 0.0
    tasks: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def load_scenario(path) -> dict:
    """Read a scenario JSON file: a name plus tasks with question, gold, contexts."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "tasks" not in data:
        raise ValueError("scenario must be an object with a tasks list")
    return data


def load_adapter(path: str) -> Callable[[dict, str], str]:
    """Resolve an adapter from a dotted path, so a runner plugs in without a fork.

    path is "module:callable", for example "mytokes:adapter" or
    "tokescore.bench:extractive_adapter". Anything that fails to resolve is a
    ValueError with the path in it, so the CLI can print one line and exit.
    """
    module_name, sep, attr = (path or "").partition(":")
    if not sep or not module_name or not attr:
        raise ValueError(f"adapter must be module:callable, got {path!r}")
    try:
        module = importlib.import_module(module_name)
    except Exception as exc:  # ImportError, but a module may fail on import too
        raise ValueError(f"cannot import adapter module {module_name!r} from {path!r}: {exc}") from exc
    try:
        adapter = getattr(module, attr)
    except AttributeError as exc:
        raise ValueError(f"adapter {path!r} is not there: module {module_name!r} has no {attr!r}") from exc
    if not callable(adapter):
        raise ValueError(f"adapter {path!r} is not callable: {adapter!r}")
    return adapter


def _split_answer(result):
    """Split what an adapter returned into (answer text, usage or None).

    An adapter may return a plain string, or a dict carrying the answer under
    "answer"/"text" plus the provider's own counts under "input_tokens",
    "output_tokens", "context_tokens". A live runner reports what the API
    charged; the estimator is only the fallback for adapters that cannot know.
    """
    if isinstance(result, str):
        return result, None
    if isinstance(result, dict):
        text = result.get("answer", result.get("text", ""))
        return (text or ""), result
    return str(result or ""), None


def _tokens(usage, key, fallback):
    """The adapter's own count when it reported one, else the estimate."""
    if isinstance(usage, dict):
        value = usage.get(key)
        if int_or_none(value) is not None:
            return int(value)
    return fallback


def int_or_none(value):
    """An int if value is a non-negative whole number, else None."""
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def run_scenario(scenario, adapter: Callable[[dict, str], str], context_key: str = "context",
                 system: str = "default", quality_gate: float = 1.0,
                 price_in_usd: float = 0.0, price_out_usd: float = 0.0,
                 seconds_budget_s: float = 0.0) -> BenchResult:
    """Run every task through one adapter and total the components.

    context_key names the field holding what the runner is given this run, which
    is how the same tasks are measured with memory and without it. The score is
    the mean quality only when it clears the gate, else 0.

    seconds_budget_s is an optional wall-clock budget for the whole run: 0
    means no time term at all (the default, so existing runs are unchanged).
    When set, each arm also gets a time_factor, min(1, budget/seconds), and a
    time_score, 100 * mean_quality * time_factor. Quality is never moved by it.
    """
    rows = []
    for task in scenario.get("tasks", []):
        context = task.get(context_key, "") or ""
        question = task.get("question", "") or ""
        started = time.perf_counter()
        answer = adapter(task, context) or ""
        seconds = time.perf_counter() - started
        answer, usage = _split_answer(answer)
        q = quality(task.get("gold", []), answer)
        rows.append(TaskResult(
            id=str(task.get("id", "")),
            question=question,
            answer=answer,
            quality=round(q, 6),
            passed=q >= quality_gate,
            input_tokens=_tokens(usage, "input_tokens",
                                 count_tokens(question) + count_tokens(context)),
            output_tokens=_tokens(usage, "output_tokens", count_tokens(answer)),
            context_tokens=_tokens(usage, "context_tokens", count_tokens(context)),
            seconds=round(seconds, 6),
            seconds_budget_s=round(float(seconds_budget_s or 0.0), 6),
        ))
    n = len(rows)
    mean_quality = sum(r.quality for r in rows) / n if n else 0.0
    passed = bool(n) and mean_quality >= quality_gate
    input_tokens = sum(r.input_tokens for r in rows)
    output_tokens = sum(r.output_tokens for r in rows)
    context_tokens = sum(r.context_tokens for r in rows)
    cost = input_tokens / 1e6 * price_in_usd + output_tokens / 1e6 * price_out_usd
    seconds = sum(r.seconds for r in rows)
    budget = float(seconds_budget_s or 0.0)
    if budget > 0 and seconds > 0:
        time_factor = min(1.0, budget / seconds)
    else:
        time_factor = 1.0
    time_factor = round(time_factor, 6)
    return BenchResult(
        scenario=str(scenario.get("name", "")),
        system=system,
        quality_gate=round(float(quality_gate), 6),
        tasks_n=n,
        passed=passed,
        score=round(100.0 * mean_quality, 6) if passed else 0.0,
        mean_quality=round(mean_quality, 6),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        context_tokens=context_tokens,
        seconds=round(seconds, 6),
        seconds_budget_s=round(budget, 6),
        time_factor=time_factor,
        time_score=round(100.0 * mean_quality * time_factor, 6) if passed else 0.0,
        cost_usd=round(cost, 9),
        tasks=rows,
    )


def compare(memory: BenchResult, baseline: BenchResult) -> dict:
    """The deltas a report shows beside the absolute numbers."""
    return {
        "quality_delta": round(memory.mean_quality - baseline.mean_quality, 6),
        "input_token_delta": memory.input_tokens - baseline.input_tokens,
        "output_token_delta": memory.output_tokens - baseline.output_tokens,
        "context_token_delta": memory.context_tokens - baseline.context_tokens,
        "seconds_delta": round(memory.seconds - baseline.seconds, 6),
        "cost_delta_usd": round(memory.cost_usd - baseline.cost_usd, 9),
        "time_factor_delta": round(memory.time_factor - baseline.time_factor, 6),
        "time_score_delta": round(memory.time_score - baseline.time_score, 6),
        "gate_pass": memory.passed,
    }


def report(scenario, adapter=extractive_adapter, quality_gate=1.0,
           memory_key="memory", baseline_key="baseline",
           price_in_usd=0.0, price_out_usd=0.0, baseline_adapter=None,
           seconds_budget_s=None) -> dict:
    """Run one scenario with memory and without it, and return both plus deltas.

    One scenario, two contexts, one callable -- that is enough whenever the
    difference between the runs lives in the task text. It is NOT enough for a
    runner whose own state differs between them: a seat with a memory of its
    own answers the no-memory run from what it remembers, because the callable
    is the same object and it kept it. So the baseline run may be handed its
    own adapter -- a second seat, or the same one told to forget -- and the
    delta then says whether that memory paid for itself, in quality against
    tokens and seconds.

    seconds_budget_s defaults to the scenario's own "seconds_budget_s" field
    when not passed, so a scenario can carry its own time budget in the file.
    """
    baseline_adapter = adapter if baseline_adapter is None else baseline_adapter
    if seconds_budget_s is None:
        seconds_budget_s = float(scenario.get("seconds_budget_s", 0.0) or 0.0)
    memory = run_scenario(scenario, adapter, memory_key, "memory", quality_gate,
                          price_in_usd, price_out_usd, seconds_budget_s)
    baseline = run_scenario(scenario, baseline_adapter, baseline_key, "no-memory",
                            quality_gate, price_in_usd, price_out_usd, seconds_budget_s)
    return {
        "scenario": memory.scenario,
        "memory": memory.as_dict(),
        "baseline": baseline.as_dict(),
        "delta": compare(memory, baseline),
    }


def _print_report(rep: dict) -> None:
    mem = rep["memory"]
    base = rep["baseline"]
    delta = rep["delta"]
    print("scenario: " + rep["scenario"])
    print("task       memory_q no_mem_q   delta")
    for m, b in zip(mem["tasks"], base["tasks"]):
        print("%-10s %8.3f %8.3f %+7.3f" % (m["id"], m["quality"], b["quality"],
                                            m["quality"] - b["quality"]))
    print("mean quality %8.3f %8.3f %+7.3f" % (mem["mean_quality"], base["mean_quality"],
                                               delta["quality_delta"]))
    print("input tokens %8d %8d %+8d" % (mem["input_tokens"], base["input_tokens"],
                                          delta["input_token_delta"]))
    print("output tokens %8d %8d %+8d" % (mem["output_tokens"], base["output_tokens"],
                                           delta["output_token_delta"]))
    print("context tokens %8d %8d %+8d" % (mem["context_tokens"], base["context_tokens"],
                                            delta["context_token_delta"]))
    print("seconds %8.4f %8.4f %+8.4f" % (mem["seconds"], base["seconds"], delta["seconds_delta"]))
    print("time factor %8.3f %8.3f %+8.3f" % (mem["time_factor"], base["time_factor"],
                                                 delta["time_factor_delta"]))
    print("time score %8.3f %8.3f %+8.3f" % (mem["time_score"], base["time_score"],
                                               delta["time_score_delta"]))
    print("cost usd %8.6f %8.6f %+8.6f" % (mem["cost_usd"], base["cost_usd"],
                                           delta["cost_delta_usd"]))
    print("gate %.2f %8s %8s %8s" % (mem["quality_gate"],
                                     "PASS" if mem["passed"] else "FAIL",
                                     "PASS" if base["passed"] else "FAIL",
                                     delta["gate_pass"]))
    print("gated score %8.3f %8.3f" % (mem["score"], base["score"]))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="tokescore.bench",
        description="Score a runner against a no-memory baseline on repeatable tasks.")
    parser.add_argument("scenario", help="scenario JSON file")
    parser.add_argument("--memory-context", default="memory",
                        help="field holding the runner's memory context")
    parser.add_argument("--baseline-context", default="baseline",
                        help="field holding the no-memory context")
    parser.add_argument("--gate", type=float, default=1.0,
                        help="mean quality a run must reach to score anything")
    parser.add_argument("--price-in", type=float, default=0.0,
                        help="USD per 1M input tokens, for the cost column")
    parser.add_argument("--price-out", type=float, default=0.0,
                        help="USD per 1M output tokens, for the cost column")
    parser.add_argument("--seconds-budget", type=float, default=None,
                        help="optional wall-clock budget for the whole run; "
                        "when set, the report adds a time factor (at most 1) "
                        "and a time score beside the quality score. Never "
                        "moves the quality gate. Default: the scenario's own "
                        "seconds_budget_s field, else 0 (no time term)")
    parser.add_argument("--adapter", default="tokescore.bench:extractive_adapter",
                        help="module:callable plugging in the runner (default: the "
                             "offline extractive stand-in)")
    parser.add_argument("--baseline-adapter", default=None,
                        help="module:callable for the no-memory run when the "
                        "runner's own state differs (default: --adapter)")
    parser.add_argument("--json", action="store_true", help="print the whole result as JSON")
    args = parser.parse_args(argv)
    try:
        scenario = load_scenario(args.scenario)
        adapter = load_adapter(args.adapter)
        baseline_adapter = load_adapter(args.baseline_adapter) if args.baseline_adapter else None
    except (OSError, ValueError) as exc:
        print(f"tokescore.bench: error: {exc}", file=sys.stderr)
        return 2
    try:
        rep = report(scenario, adapter, args.gate, args.memory_context,
                     args.baseline_context, args.price_in, args.price_out,
                     args.baseline_adapter and baseline_adapter,
                     args.seconds_budget)
    except RuntimeError as exc:
        # An adapter that fails mid-run (a dead door, a refusal, a timeout) must
        # read as one line, not a traceback: the run told the truth and there is
        # nothing to fix by reading a stack of urllib frames. Exit 1, distinct
        # from the 2 that names a bad path, so a wrapper can tell them apart.
        print(f"tokescore.bench: error: adapter {args.adapter} failed: "
              f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(rep, indent=2, sort_keys=True))
    else:
        _print_report(rep)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
