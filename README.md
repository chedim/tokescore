# tokescore

`tokescore` scores an **AI runner**, not a text. A runner -- membrane/babyseat,
grokbot, opencode, or whatever comes next -- is a persistent agent that answers
one turn at a time with a memory behind it. What is worth scoring is what it
*delivered* against what it *spent*: answer quality per token of input, output
and context carry, plus seconds and dollars.

Its purpose is to **guide development**: run the same scenario before and after
a change to the memory or to the runner, and see whether the change bought real
recall or only bought a smaller token bill.

> **Scope:** tokescore does not judge factual truth and does not compare texts.
> It measures whether a runner produced an acceptable answer and what that cost.
> A wrong but fluent answer scores zero by construction, because quality sits
> behind a gate.

## The score

A run is a scenario: repeatable tasks, each with a question, a list of
acceptable answers (`gold`), and the context the runner is given for that run.
Each task produces two independent things:

```
quality   = share of the best gold answer's terms the answer actually contains
resources = input_tokens, output_tokens, context_tokens, seconds, cost_usd
score     = 100 * mean_quality if mean_quality >= gate else 0
```

- The **gate** (default `1.0`) is the point: below it the score is 0, so token
  savings can never pay for a lost answer. A silent runner spends nothing and
  scores nothing.
- Resources are reported **beside** the score, never folded into it. Trading
  quality for tokens is the failure mode being measured, not a discount.
- `gold` is any-of: a paraphrase keeping the key terms counts in full.
- `quality` is a cheap deterministic proxy, not a judge: good enough to rank a
  runner against itself across changes, not a verdict on correctness.

```python
from tokescore import score_runner

result = score_runner(["sqlite"], "We use SQLite.", input_tokens=20,
                    output_tokens=4, context_tokens=15, price_in_usd=3.0,
                    price_out_usd=15.0)
print(result.score)      # 100.0
print(result.as_dict())  # every component, none of them folded in
```

## Runners

A runner plugs in through one function, `adapter(task, context) -> str`: given
the task and the memory context handed to it this run, return the answer. The
tasks, the gate and the arithmetic stay fixed while the runner varies, so two
runners -- or two memory designs behind the same runner -- are directly
comparable on the same scenario.

```python
from tokescore.bench import load_scenario, report

scenario = load_scenario("scenarios/memory_selftest.json")
rep = report(scenario, adapter=membrane_adapter)
rep["memory"]["score"], rep["delta"]  # gated score, and the deltas beside it
```

## Run a benchmark

The same tasks run twice -- once with the runner's memory context and once
against a no-memory baseline -- so the delta is a property of the memory
rather than of the questions.

No network, no model, no API key: a deterministic extractive stand-in ships
with the harness, so a run is reproducible offline and any machine can check a
number someone else published.

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/memory_selftest.json
scenario: tokescore-memory-selftest
task       memory_q no_mem_q   delta
...
mean quality 1.000 0.000 +1.000
input tokens 51 16 +35
gate 1.00 PASS FAIL True
gated score 100.000 0.000
```

`--price-in` / `--price-out` add a USD column from your runner's token prices;
`--gate` moves the bar; `--json` emits the whole result including every task
row.

## Layout

`src/tokescore/runner.py` is the scorer (token counting, quality, gate,
`score_runner`); `src/tokescore/bench.py` is the harness (scenario loading,
adapter, run/compare/report, CLI). Python 3.10+, no runtime dependencies.

```sh
python3 -m pytest -q     # or: python3 -m unittest discover -s tests -v
```

CI (`.github/workflows/ci.yml`) runs the suite on every push and pull request
across Python 3.10, 3.12 and 3.14, and re-runs the offline benchmark self-test,
so "green" does not depend on someone remembering to type it.
