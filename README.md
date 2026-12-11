# tokescore

`tokescore` scores an **AI runner**, not a text: what it *delivered* against what
it *spent*. A run is a scenario of repeatable tasks, each with a question, a list
of acceptable answers (`gold`), and the context the runner is handed for that
run. The same tasks run twice -- once with the runner's memory context and once
without -- so the delta is a property of the memory, not of the questions.

Its purpose is to **guide development**: run the same scenario before and after a
change to the memory or to the runner, and see whether the change bought real
recall or only bought a smaller token bill.

> **Scope:** tokescore does not judge factual truth and does not compare texts.
> It measures whether a runner produced an acceptable answer and what that cost.
> A wrong but fluent answer scores zero by construction, because quality sits
> behind a gate.

## 1. Rankings and scores

The table below is **generated**, not typed: it is the output of
`python3 bench/rank.py`, which reads every committed `bench/*.json` (each one a
`tokescore.bench --json` dump). Regenerate it after any run, so a hand-edited row
cannot survive a re-run.

<!-- rank.py output -->

| runner | arm | quality | score | gate | in | out | ctx | sec | tfact | tscore |
|---|---|---|---|---|---|---|---|---|---|---|
| tokescore-memory-selftest | memory | 1.000 | 100.0 | PASS | 51 | 35 | 35 | 0.0 | 1.00 | 100.0 |
| tokescore-memory-selftest | baseline | 0.000 | 0.0 | fail | 16 | 0 | 0 | 0.0 | 1.00 | 0.0 |
| tokescore-history | memory | 1.000 | 100.0 | PASS | 138 | 93 | 93 | 0.0 | 1.00 | 100.0 |
| tokescore-history | baseline | 0.000 | 0.0 | fail | 45 | 0 | 0 | 0.0 | 1.00 | 0.0 |
| tokescore-history / qwen2.5:7b-instruct | memory | 0.750 | 0.0 | fail | 347 | 1654 | 93 | 68.0 | 1.00 | 0.0 |
| tokescore-history / qwen2.5:7b-instruct | baseline | 0.167 | 0.0 | fail | 228 | 1304 | 0 | 50.5 | 1.00 | 0.0 |

`quality` is the share of the best gold answer's terms the answer contains;
`score` is `100 * mean_quality` only when the mean clears the gate, else 0; the
rest are the resources reported *beside* the score and never folded into it.

### What the table says, read honestly

- **The extractive rows are a control, not a claim.** The offline stand-in reads
  the context it is handed, so it scores 1.000 with memory and 0.000 without *by
  construction*. That is the harness proving itself end to end -- it is not
  evidence that any real runner recalls anything.
- **The live row is the interesting one.** A local `qwen2.5:7b-instruct` (keyless
  Ollama) reaches 0.750 with the memory context against 0.167 without it: memory
  lifts recall for **+119 input / +350 output tokens and +17 s**. Neither arm
  clears the default gate of 1.0, so both score **0** -- the honest headline is
  that this model is not yet good enough to *earn* a score, not that it is cheap.
- **A zero here is information, not a failure.** The gate is the point: token
  savings can never pay for a lost answer, so a run that loses one task's answer
  scores nothing however few tokens it spent.

```console
# regenerate the table from the committed runs
$ python3 bench/rank.py

# add a row: any bench run written with --json lands in bench/
$ PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json \
    --json > bench/tokescore-history.<runner>.json
```

Contributions are the runs themselves: a committed `bench/*.json` is a row, and
the provenance (door, model, key, command) travels inside the file under
`_provenance`.

## 2. Methodology

What the numbers are, and where they can be wrong.

### The score

```
quality     = share of the best gold answer's terms the answer actually contains
resources   = input_tokens, output_tokens, context_tokens, seconds, cost_usd
score       = 100 * mean_quality if mean_quality >= gate else 0
time factor = min(1, budget / seconds), only when a budget is set
time score  = 100 * mean_quality * time_factor, only when the gate passes
```

- **The gate** (default `1.0`) is the point: below it the score is 0. A silent
  runner spends nothing and scores nothing.
- **Resources are reported beside the score, never folded in.** Trading quality
  for tokens is the failure mode being measured, not a discount.
- **Time is a run's own wall-clock seconds, and it is scored second.** Every task
  is timed from `perf_counter` around the adapter call, so the harness latency an
  agent carries (a slow door, a long think) is part of what the run costs. Pass
  `--seconds-budget` (or set `seconds_budget_s` in the scenario) and each arm also
  gets a `time factor`, `min(1, budget/seconds)`, and a `time score`, the quality
  score scaled by it. Two runs of equal quality are then comparable on time. The
  two things time may never do: it never opens the quality gate (a fast wrong
  answer is still zero) and it never moves `mean_quality` (quality is truth, time
  is a tiebreak). No budget means no time term at all, so old runs are unchanged.
- `gold` is **any-of**: a paraphrase keeping the key terms counts in full.
- `quality` is a **cheap deterministic proxy, not a judge** -- good enough to rank
  a runner against itself across changes, not a verdict on correctness.

### Where the honesty lives

- **Token counts are estimates unless the runner reports its own.** A live door
  reports `prompt_tokens` / `completion_tokens` and those win; a door that sends
  no usage leaves the word-count estimate in place. A delivered chat row reports
  no cost at all, so the seat adapter states the counts it can and the estimate
  stands behind the rest. Treat token columns as direction, not accounting.
- **A live model is not reproducible byte for byte.** The `qwen2.5:7b-instruct`
  row above moved between runs (an earlier run gave 1.000 / 0.083; this one gave
  0.750 / 0.167) and per-task answers move with it. The *direction* is stable --
  the memory arm sits far above the no-memory arm every time -- the digits are
  not. Any published live number carries the run it came from, in the JSON.
- **Seconds are not portable across machines or harnesses.** A local 7b model on
  a laptop and the same model behind a busy shared door are not the same run; the
  time column measures the harness the run actually used, not the model in the
  abstract. Compare seconds only within one harness, and prefer the budget-scaled
  `time score` over raw wall-clock when ranking across doors.
- **The seat is swapped by config, not rewritten.** When a runner's own state
  differs between arms, one adapter cannot play both parts: the same callable
  answers the no-memory run from what it remembers. `--baseline-adapter` names a
  second callable (a fresh seat) so the number that moves is the seat's memory.
- **A claim can be caught out.** An earlier "15:1" table in this project varied
  the *model*, not the *seat*, and said so only in the surrounding prose. The
  fix is the rule this section follows: a number is only evidence about what the
  command actually varied.

## Runners

A runner plugs in through one function, `adapter(task, context)`: given the task
and the memory context handed to it this run, return the answer. The tasks, the
gate and the arithmetic stay fixed while the runner varies, so two runners -- or
two memory designs behind the same runner -- are directly comparable.

Return a string, or a dict `{"answer": ..., "input_tokens": n, "output_tokens":
 n, "context_tokens": n}` when the runner knows what its provider billed. You do
not fork to score a runner; point the CLI at it by dotted path:

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json \
    --adapter membrane_tokes:adapter
```

An unresolvable path is one line on stderr and exit 2, not a traceback; an
adapter that fails mid-run (a dead door, a refusal, a timeout) is one line and
exit 1, so a wrapper can tell them apart.

### Any `/v1/chat/completions` door as the runner

`tokescore.runners.openai_compat:chat_adapter` scores a runner you reach over
HTTP -- OpenAI, Groq, Together, OpenRouter, Ollama, vLLM, LM Studio -- because
they answer the same request and report the same usage block. No fork, nothing
to install: a URL and a key.

```console
$ TOKESCORE_OPENAI_URL=http://127.0.0.1:11434/v1 \
  TOKESCORE_OPENAI_MODEL=qwen2.5:7b-instruct \
  PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json \
    --adapter tokescore.runners.openai_compat:chat_adapter
```

`TOKESCORE_OPENAI_URL` (default `https://api.openai.com/v1`), `_KEY` (bearer
token; unset means no `Authorization` header, for a local door), `_MODEL`
(required -- there is no honest default), `_TIMEOUT_S` (default 120), `_SYSTEM`.
A refusal, a transport failure or an empty answer raises instead of scoring 0,
because an unpaid or broken door must not read as a cheap honest run.

### A live seat as the runner

`tokescore.seat:chat_adapter` drives a running seat through its own chat: the
question and the run's context go in as one message, and the bench scores the
words the seat answers with. `TOKESCORE_SEAT_URL`, `_TOKEN`, `_TIMEOUT_S`
(default 300), `_POLL_S` (default 0.5), `_SENDER`. The adapter scores a row only
if it was not written by the asker and it names a sender -- otherwise it would
score your own question back at you. It snapshots the ids before it posts and
takes the first new one; a seat that never answers raises `SeatError` rather than
returning `""`.

Point it at a **disposable** seat, never the one someone is talking through:
every task becomes a real message in that chat.

A bare `cliffvm run <app>` has a door and no reactor -- nothing answers there,
which is a timeout, not a zero. A seat that answers is the launcher's (a seat
with its peers), and that is what this adapter is for.

## Scenarios

Two ship with the package, both offline and both re-run by CI:

- `scenarios/memory_selftest.json` -- three tasks proving the harness end to
  end: memory answers, no-memory does not, a silent run scores 0.
- `scenarios/tokescore_history.json` -- six tasks taken from this project's own
  history (a commit hash, the test count, the Python the venv runs, the gate
  rule, the project's purpose). Writing them is how a scenario stops being
  invented trivia and starts being the thing a change has to keep true.

A scenario is data, not code: `name`, `tasks`, and per task `id`, `question`, a
`gold` any-of list, and the two contexts (`memory`, `baseline`). Add your own and
point the harness at it; nothing in the code knows about either file.

> **Note:** CI asserts that every file under `scenarios/` is re-run by the
> workflow, so a new scenario needs a line in `.github/workflows/ci.yml` too.

## Run a benchmark

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/memory_selftest.json
scenario: tokescore-memory-selftest
task       memory_q no_mem_q   delta
mean quality 1.000 0.000 +1.000
input tokens 51 16 +35
gate 1.00 PASS FAIL True
gated score 100.000 0.000
```

`--adapter` names the runner (default: the offline extractive stand-in);
`--baseline-adapter` names the runner for the no-memory run when the same one
cannot play both parts; `--price-in` / `--price-out` add a USD column; `--gate`
moves the bar; `--json` emits the whole result including every task row -- which
is what `bench/rank.py` consumes.

A deterministic **extractive stand-in** ships with the harness: no network, no
model, no key, so a run is reproducible offline and any machine can check a
number someone else published.

## As a cliffvm application

`cliff/tokescore.c1f` is the scorer as a [cliffvm](https://github.com/chedim/cliffvm)
app: the folder is two packs (`boot.c1f`, `score.c1f`) and the scoring is graph
getters -- no Python in the loop, one binary.

```console
$ cliffvm run cliff/tokescore.c1f --store tokescore.sqlite3 --port 4096
$ curl -s -X POST localhost:4096/score -H 'content-type: application/json' \
    -d '{"gold": ["We use SQLite."], "answer": "We use SQLite for this."}'
{"score":100.0,"passed":true,"gate":1.0,"quality":1.0,...}
```

`POST /score` takes `gold`, `answer`, `gate`, `input_tokens`, `output_tokens`,
`context_tokens`, `seconds`, `price_in`, `price_out`, and answers exactly the
keys `RunnerScore.as_dict()` has. `tests/test_cliff_app.py` checks parity case by
case against `score_runner` when the env `CLIFFVM` names a binary.

## Layout

- `src/tokescore/runner.py` -- the scorer (token counting, quality, gate,
  `score_runner`).
- `src/tokescore/bench.py` -- the harness (scenario loading, adapter resolution,
  run/compare/report, CLI).
- `src/tokescore/seat.py` -- the live seat runner.
- `src/tokescore/runners/openai_compat.py` -- the HTTP door runner.
- `bench/` -- committed run outputs and `rank.py`, the table generator.
- `cliff/` -- the scorer as a cliffvm app.

Python 3.10+, no runtime dependencies.

```sh
python3 -m pytest -q     # or: python3 -m unittest discover -s tests -v
```

CI (`.github/workflows/ci.yml`) runs the suite on every push and pull request
across Python 3.10, 3.12 and 3.14, and re-runs both offline scenarios, so
"green" does not depend on someone remembering to type it.