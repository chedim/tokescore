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

A runner plugs in through one function, `adapter(task, context)`: given the
task and the memory context handed to it this run, return the answer. The
tasks, the gate and the arithmetic stay fixed while the runner varies, so two
runners -- or two memory designs behind the same runner -- are directly
comparable on the same scenario.

Return a string, or a dict `{"answer": ..., "input_tokens": n,
"output_tokens": n, "context_tokens": n}` when the runner knows what its
provider billed: those counts are the ones totalled instead of the word
estimate, which stays the fallback for adapters that cannot know (`"text"`
works in place of `"answer"`; nonsense counts fall back rather than zero).

You do not fork to score a runner. Point the CLI at it by dotted path:

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json \
    --adapter membrane_tokes:adapter
```

An unresolvable path is one line on stderr and exit 2, not a traceback:

```console
$ PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json --adapter nope:x
tokescore.bench: error: cannot import adapter module 'nope' from 'nope:x': No module named 'nope'
```

### A live seat as the runner

`tokescore.seat:chat_adapter` drives a running seat through its own chat: the
question and the run's context go in as one message, and the bench scores the
words the seat answers with. Turn-key, no fork, only the environment:

```console
$ TOKESCORE_SEAT_URL=http://127.0.0.1:4097 \
  TOKESCORE_SEAT_TOKEN=... \
  PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json \
    --adapter tokescore.seat:chat_adapter
```

`TOKESCORE_SEAT_TIMEOUT_S` (default 300) is the per-task wait,
`TOKESCORE_SEAT_POLL_S` (default 0.5) the poll interval, and
`TOKESCORE_SEAT_SENDER` pins whose message counts as the answer (unset: any
sender that is not you). A seat's chat is not a pure question/answer channel:
your own post lands in it, and a chat may also carry echoes, tool lines or a
second voice. The adapter therefore scores a row only if it was not written by
the asker and it names a sender -- otherwise it would score your own question
back at you, which is a very flattering zero.

Two things this adapter is careful about, because both would turn a broken seat
into a flattering report:

- **It scores the answer that came after the question.** A chat is a flat list,
  so an older message is one `?limit=` away from being mistaken for the reply;
  the adapter snapshots the ids before it posts and takes the first new one.
- **A seat that never answers raises `SeatError`, it does not return `""`.** An
  empty answer scores zero, which reads as an honest, cheap failure rather than
  a timeout.

Point it at a **disposable** seat, never the one someone is talking through:
per the contract every task becomes a real message in that chat, and a seat
with a reactor answers each one.

A bare `cliffvm run <app>` has a door and no reactor -- nothing answers there,
which is the timeout above, not a zero. A seat that answers is the launcher's
(a seat with its peers), and that is what this adapter is for.

`4097` is a default, not a promise. On a machine where the launcher is running
it is usually the live seat -- the one someone is talking through -- so a run
that leans on the default with a token in the environment posts every task into
a real chat. Say which seat explicitly; it costs one line and removes the
collision. (Without a token the live seat answers 401, so the mistake is loud
rather than silent.)

In-process, the same function is a keyword argument, and `load_adapter` resolves
the dotted path for you:

```python
from tokescore.bench import load_scenario, load_adapter, report

scenario = load_scenario("scenarios/memory_selftest.json")
adapter = load_adapter("membrane_tokes:adapter")
rep = report(scenario, adapter=adapter)
rep["memory"]["score"], rep["delta"]  # gated score, and the deltas beside it
```

### Any `/v1/chat/completions` door as the runner

`tokescore.runners.openai_compat:chat_adapter` scores a runner you reach over
HTTP -- OpenAI, Groq, Together, OpenRouter, Ollama, vLLM, LM Studio -- because
they all answer the same request and report the same usage block. No fork, and
nothing new to install -- a URL and a key:

```console
$ TOKESCORE_OPENAI_MODEL=... PYTHONPATH=src python -m tokescore.bench \
    scenarios/tokescore_history.json \
    --adapter tokescore.runners.openai_compat:chat_adapter
```

`TOKESCORE_OPENAI_URL` (default `https://api.openai.com/v1`), `_KEY` (bearer
token; unset means no `Authorization` header, for a local door), `_MODEL`
(required -- there is no honest default), `_TIMEOUT_S` (default 120) and
`_SYSTEM` (a system message only when you set one). The door's own
`prompt_tokens`/`completion_tokens` become the reported counts; a door that
sends no usage leaves the word estimate in place. A refusal, a transport
failure or an empty answer raises instead of scoring 0, because an unpaid or
broken door must not read as a cheap honest run.

## Scenarios

Two ship with the package, both offline and both re-run by CI:

- `scenarios/memory_selftest.json` -- three tasks proving the harness from end to
  end: memory answers, no-memory does not, a silent run scores 0.
- `scenarios/tokescore_history.json` -- six tasks taken from this project's own
  history (a commit hash, the test count, the Python the venv runs, the gate
  rule, the project's purpose). Writing them is how a scenario stops being
  invented trivia and starts being the thing a change has to keep true.

A scenario is data, not code: `name`, `tasks`, and per task `id`, `question`, a
`gold` any-of list, and the two contexts (`memory`, `baseline`). Add your own and
point the harness at it; nothing in the code knows about either file.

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
`context_tokens`, `seconds`, `price_in`, `price_out`, and answers exactly the keys
`RunnerScore.as_dict()` has. The terms are the engine's native `word` layer with an
apostrophe or a hyphen as a split -- Python's casefolded `\w+` -- and
`tests/test_cliff_app.py` checks parity case by case against `score_runner` when
the env `CLIFFVM` names a binary (`CLIFFVM` unset: the parity test skips).

What stays Python: scenarios, the bench CLI and the adapters, because running a
runner means driving *that runner's* process; the app is the scorer, which is pure
arithmetic.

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

`--adapter` names the runner to score (default: the offline stand-in);
`--baseline-adapter` names the runner for the no-memory run, when the same one
cannot play both parts; `--price-in` / `--price-out` add a USD column from your
runner's token prices; `--gate` moves the bar; `--json` emits the whole result
including every task row.

### A seat that remembers its own turns

One adapter is enough while the difference between the two runs lives in the
task text. It is not enough for a runner whose *own* state differs between
them: a seat with a memory keeps what it was told, so the same callable answers
the no-memory run out of what it remembers and the delta reads as a hard-won
zero. Hand the baseline run its own seat instead:

```console
$ TOKESCORE_SEAT_URL=http://127.0.0.1:4097   PYTHONPATH=src python -m tokescore.bench scenarios/tokescore_history.json     --adapter tokescore.seat:chat_adapter --baseline-adapter fresh_seat:chat_adapter
```

`fresh_seat:chat_adapter` is any second callable with the same one-function
contract -- a disposable seat launched with `cliffvm run <app> --data-dir
/tmp/bench-nomem` and pointed at by its own `TOKESCORE_SEAT_URL`. Same
scenario, same questions, same gate: only the seat varies, so the number that
moves is the seat's memory. Left unset, `--baseline-adapter` is `--adapter` and
the run is exactly what it was.

## Layout

`src/tokescore/runner.py` is the scorer (token counting, quality, gate,
`score_runner`); `src/tokescore/bench.py` is the harness (scenario loading,
adapter resolution, run/compare/report, CLI); `src/tokescore/seat.py` is the
live runner (`chat_adapter`: ask a running seat's own chat).
Python 3.10+, no runtime dependencies.

```sh
python3 -m pytest -q     # or: python3 -m unittest discover -s tests -v
```

CI (`.github/workflows/ci.yml`) runs the suite on every push and pull request
across Python 3.10, 3.12 and 3.14, and re-runs the offline benchmark self-test,
so "green" does not depend on someone remembering to type it.
