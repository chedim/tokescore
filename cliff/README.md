# tokescore as a cliffvm application

`cliff/tokescore.c1f` is the same scorer as a **cliffvm app**: the folder is two packs and the
scoring is graph getters -- no Python, no process in between, one binary.

```console
$ cliffvm run cliff/tokescore.c1f --store tokescore.sqlite3 --port 4096
$ curl -s localhost:4096/health
{"ok":true,"app":"tokescore","version":"0.1.0"}
$ curl -s -X POST localhost:4096/score -H 'content-type: application/json' \
    -d '{"gold": ["We use SQLite."], "answer": "We use SQLite for this.",
         "input_tokens": 20, "output_tokens": 4, "context_tokens": 15,
         "price_in": 3.0, "price_out": 15.0}'
{"score":100.0,"passed":true,"gate":1.0,"quality":1.0,"input_tokens":20,
 "output_tokens":4,"context_tokens":15,"seconds":0.0,"cost_usd":0.00012}
```

- `boot.c1f` -- opens the door when the seat says it started (`Boot.started` -> `Http.listen`).
- `score.c1f` -- the Request getters: `terms`, `quality` (gold is any-of), the gate, `score`,
  `cost_usd`. Every component is reported beside the score, never folded into it.
- The terms are the native tokenizer's `word` layer (UAX #29) with an apostrophe or a hyphen
  as a split, which is the same set Python's `\w+` casefolded gives: `tests/test_cliff_app.py`
  checks parity with `tokescore.runner.score_runner` case by case when `CLIFFVM` names a binary.

What stays Python: scenarios, the bench CLI, the adapters (`adapter(task, context) -> str`),
because running a runner is a driver of *that* runner's process; the app is the scorer, which is
pure arithmetic. Point `cliffvm` at this folder next to a seat and the seat's door and the
scorer's door are the same kind of door.
