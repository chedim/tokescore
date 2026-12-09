# tokescore

`tokescore` is a small, dependency-free Python library and CLI for comparing an
original text with a compressed candidate. It rewards token savings, but scales
them by how much of the original wording survives.

> **Scope:** this is a transparent compression heuristic, not a judge of factual
> or semantic correctness. A short but misleading candidate can still score
> well if it retains enough original words.

## Score

For non-empty original text:

```
compression_ratio = max(0, 1 - candidate_tokens / original_tokens)
score = 100 * compression_ratio * lexical_recall
```

- Tokens are Unicode `\w+` word tokens, not model-specific BPE tokens.
- Lexical recall is case-insensitive and punctuation-insensitive. It uses
  multiset counts, so duplicated words must occur sufficiently often to count
  more than once. Extra candidate words cannot increase recall.
- Unchanged, expanded, and empty candidates score zero. Empty originals also
  score zero.
- The result includes the raw token counts, savings, compression ratio, and
  lexical recall so every score can be inspected.

## Use from Python

The package supports Python 3.10+ and has no runtime dependencies. From a
checkout, either install it or set `PYTHONPATH=src`:

```python
from tokescore import score

result = score(
    "The quick brown fox jumps over the lazy dog",
    "quick fox dog",
)
print(result.score)           # 22.222222
print(result.as_dict())       # all component metrics
```

## CLI

After installation:

```sh
tokescore --original-file original.txt --candidate-file summary.txt
tokescore --original "one two three four" --candidate "one two" --json
```

Without installation, replace `tokescore` with
`PYTHONPATH=src python3 -m tokescore`.

Exactly one of `--original` and `--original-file` is required, and likewise for
the candidate. A file argument of `-` reads UTF-8 text from standard input; only
one side may use standard input. Human-readable output is the default; `--json`
produces a stable object suitable for other programs. Invalid arguments and
file errors return status 2.

Example JSON result:

```json
{
  "candidate_tokens": 2,
  "compression_ratio": 0.5,
  "lexical_recall": 0.5,
  "original_tokens": 4,
  "score": 25.0,
  "tokens_saved": 2
}
```

## Development

Run the standard-library test suite from the project root:

```sh
python3 -m unittest discover -s tests -v
```

The source layout separates deterministic tokenization and scoring
(`core.py`) from argument parsing and I/O (`cli.py`). The public API is exported
from `tokescore/__init__.py`.

## Memory benchmark (local, gated)

The second half of tokescore scores a *system*, not a text: it runs repeatable
memory tasks against a no-memory baseline and reports the components
separately. Nothing here needs a network, a model or an API key.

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

A scenario is a JSON file of `tasks`, each with an `id`, a `question`, a
`gold` list of acceptable answers, and the context the system is given per
run (`memory` vs `baseline`). The quality of an answer is the share of the
best gold answer's terms it contains, so an empty answer is 0 and a
paraphrase that keeps the key terms still counts.

The overall score is the mean quality *behind a gate*: below the gate the
score is 0, so a cheap run that lost the answer can never outscore a correct
one. Raw tokens, cost (given prices) and latency are printed beside it and
never folded into the score.
