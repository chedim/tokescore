# tokescore

`tokescore` scores an **AI seat**, not a text. A seat is a persistent agent that
answers one turn at a time with a memory behind it, and what is worth scoring is
what it *delivered* against what it *spent*: answer quality per token of input,
output and context carry. A seat that says less and remembers less is cheap and
worthless; a seat that recalls everything and costs a mint is expensive; only
the ratio between the two means anything.

There is deliberately no text comparator here. Judging two strings against each
other -- how much shorter B is than A, how much of A's wording survived in B --
is not the question. An answer that keeps the wording and loses the point is a
failure with good compression.

> **Scope:** tokescore does not judge factual truth. It measures whether the
> seat produced an acceptable answer and what that cost. A wrong but fluent
> answer scores zero by construction, because quality sits behind a gate.

## The score

A run is a scenario: repeatable tasks, each with a question, a list of
acceptable answers (`gold`), and the context the seat is given for that run.
Each task produces two independent things:

```
quality   = share of the best gold answer's terms the answer actually contains
resources = input_tokens, output_tokens, context_tokens, seconds, cost_usd
score     = 100 * mean_quality if mean_quality >= gate else 0
```

- The **gate** (default `1.0`) is the point: below it the score is 0, so token
  savings can never pay for a lost answer. A silent seat spends nothing and
  scores nothing.
- Resources are reported **beside** the score, never folded into it. Trading
  quality for tokens is the failure mode being measured, not a discount.
- `gold` is any-of: a paraphrase keeping the key terms counts in full.

```python
from tokescore import score_seat

result = score_seat(["sqlite"], "We use SQLite.", input_tokens=20,
                    output_tokens=4, context_tokens=15, price_in_usd=3.0,
                    price_out_usd=15.0)
print(result.score)      # 100.0
print(result.as_dict())  # every component, none of them folded in
```

## Run a benchmark

The same tasks run twice -- once with the seat's memory context and once
against a no-memory baseline -- so the delta is a property of the memory
rather than of the questions.

No network, no model, no API key: a deterministic extractive stand-in ships
with the harness, so a run is reproducible offline.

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

Swap in your own adapter (`adapter(task, context) -> str`) and the harness
scores your seat against the same tasks. `--price-in` / `--price-out` add a USD
column from your token prices; `--gate` moves the bar; `--json` emits the whole
result including every task row.

## Layout

`src/tokescore/seat.py` is the scorer (token counting, quality, gate,
`score_seat`); `src/tokescore/bench.py` is the harness (scenario loading,
adapter, run/compare/report, CLI). Python 3.10+, no runtime dependencies.

```sh
python3 -m pytest -q     # or: python3 -m unittest discover -s tests -v
```

CI (`.github/workflows/ci.yml`) runs the suite on every push and pull request
across Python 3.10, 3.12 and 3.14, and re-runs the offline benchmark self-test,
so "green" does not depend on someone remembering to type it.
