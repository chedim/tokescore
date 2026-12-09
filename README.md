# tokescore

`tokescore` scores an **AI seat**, not a text. A seat is a persistent agent
that answers one turn at a time with a memory behind it, and the thing worth
scoring is what it *delivered* against what it *spent*: answer quality per
token of input, output and context carry. A seat that says less and remembers
less is cheap and worthless; a seat that recalls everything and costs a mint
is expensive; only the ratio between the two means anything.

That is deliberately not a text comparator. Judging two strings next to each
other -- how much shorter is B than A, how much of A's wording survived in B --
is one measurement *inside* the score, never the score itself. Wording overlap
is not an answer, and brevity is not a virtue.

> **Scope:** tokescore does not judge factual truth. It measures whether the
> seat produced the expected answer and what that cost. A wrong but fluent
> answer scores zero by construction, because quality sits behind a gate.

## Score

A run is a scenario: repeatable tasks, each with a question, a list of
acceptable answers (`gold`), and the context the seat is given that run. Each
task is scored on two independent axes:

```
quality   = share of the best gold answer's terms the answer actually contains
resources = input_tokens, output_tokens, context_tokens, seconds, cost_usd
score     = 100 * mean_quality   if  mean_quality >= gate   else 0
```

- The **gate** (default `1.0`) is the whole point: below it the score is 0, so
token savings can never pay for a lost answer. Empty answers score 0 even when
they spend nothing.
- Resources are reported **beside** the score, never folded into it. Trading
  quality for tokens is the failure mode being measured, not a discount.
- The same tasks run twice, with the seat's memory context and against a
  no-memory baseline, so the delta is a property of the memory rather than of
  the questions.

## Run a benchmark

No network, no model, no API key -- the harness ships with a deterministic
extractive stand-in so a run is reproducible offline:

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/memory_selftest.json
scenario: tokescore-memory-selftest
task        memory_q  no_mem_q   delta
...
mean quality     1.000     0.000   +1.000
input tokens        51        16      +35
output tokens       35         0      +35
context tokens      35         0      +35
gate 1.00         PASS      FAIL     True
gated score      100.000     0.000
```

Swap in your own adapter (`adapter(task, context) -> str`) and the harness
scores your seat against the same tasks. `--price-in` / `--price-out` add a
USD column from your token prices; `--json` emits the whole result.

## Component: the text scorer

So that a seat's compression can be inspected on its own, the library also
exports the deterministic text metric that the score is built from. It is a
component, documented and tested independently:

```
compression_ratio = max(0, 1 - candidate_tokens / original_tokens)
score             = 100 * compression_ratio * lexical_recall
```

- Tokens are Unicode `\w+` word tokens, not model-specific BPE tokens.
- `lexical_recall` is case-insensitive, punctuation-insensitive, and uses
  multiset counts, so a duplicated word must occur twice to count twice.
  Extra candidate words cannot inflate it.
- Unchanged, expanded, empty candidates and empty originals all score zero.

```python
from tokescore import score

result = score("The quick brown fox jumps over the lazy dog", "quick fox dog")
print(result.score)        # 22.222222
print(result.as_dict())    # every intermediate measurement
```

```sh
tokescore --original "one two three four" --candidate "one two" --json
PYTHONPATH=src python -m tokescore --original-file a.txt --candidate-file b.txt
```

Exactly one of `--original` / `--original-file` is required, likewise for the
candidate; `-` reads UTF-8 from stdin and only one side may use it. Bad
arguments and file errors exit with status 2.

## Development

```sh
python3 -m pytest -q                 # or: python3 -m unittest discover -s tests -v
```

`src/tokescore/core.py` holds tokenization, lexical recall and the text score;
`src/tokescore/bench.py` holds the seat benchmark (scenario loading, adapters,
quality, gate, report); `src/tokescore/cli.py` is argument parsing and I/O.
Python 3.10+, no runtime dependencies.

CI (`.github/workflows/ci.yml`) runs the whole suite on every push and pull
request across Python 3.10, 3.12 and 3.14, and re-runs the offline benchmark
self-test -- so "green" does not depend on someone remembering to type it.
