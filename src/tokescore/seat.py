"""Drive a live seat: ask the bench's tasks of a seat's own chat.

A seat's only surface that answers with a runner's words is its chat -- a
message in, a message back (a bare seat has no /v1/chat/completions, and its
chat route is the one place an answer is a message). So the adapter posts the
question with the run's context as the message body and waits for the seat's
own message to land beside it, then hands those words to the bench: the score
is what the seat delivered, and the spent tokens are counted from that answer.

Point it at a DISPOSABLE seat -- `cliffvm run <app> --data-dir /tmp/bench`,
never the seat someone is talking through: every task becomes a real message
in that chat, and its reactor will answer each one.

Configuration is the environment, so `load_adapter`'s one dotted path is all
the CLI needs:

  TOKESCORE_SEAT_URL        door base url      (default http://127.0.0.1:4097)
  TOKESCORE_SEAT_TOKEN      bearer token       (bare seats take none)
  TOKESCORE_SEAT_TIMEOUT_S  per-task wait      (default 300)
  TOKESCORE_SEAT_POLL_S     poll interval      (default 0.5)
  TOKESCORE_SEAT_SENDER     sender whose bubble is the answer (default: any
                            sender that is not us -- see wait_for_answer)
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

from .runner import count_tokens

DEFAULT_URL = "http://127.0.0.1:4097"
"""The door a disposable seat listens on when nothing says otherwise.

A default, not a promise: where the launcher is running, 4097 is usually
the live seat, so name a scratch seat instead of leaning on this."""


class SeatError(RuntimeError):
    """The seat did not answer: a transport failure or a wait that ran out.

    Raised, never swallowed into an empty answer: an empty answer scores zero,
    which would report a broken seat as a quiet, cheap, honest failure.
    """


def _base() -> str:
    return (os.environ.get("TOKESCORE_SEAT_URL") or DEFAULT_URL).rstrip("/")


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name) or default)
    except ValueError as exc:
        raise SeatError(f"{name} must be a number, got {os.environ.get(name)!r}") from exc


def _call(method: str, path: str, body: dict | None = None, timeout: float = 30.0) -> dict:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    token = os.environ.get("TOKESCORE_SEAT_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(_base() + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            raw = reply.read()
    except urllib.error.HTTPError as exc:
        raise SeatError(f"{method} {path} -> {exc.code} {exc.read()[:200]!r}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise SeatError(f"{method} {path} on {_base()} failed: {exc}") from exc
    try:
        return json.loads(raw or b"{}")
    except ValueError as exc:
        raise SeatError(f"{method} {path} answered no JSON: {raw[:200]!r}") from exc


def post_message(text: str) -> str:
    """Put one message into the chat; the seat's id for it."""
    row = _call("POST", "/membrane/chat/message", {"text": text})
    mid = row.get("id")
    if not mid:
        raise SeatError(f"the seat accepted the message but named no id: {row}")
    return str(mid)


def _recent(limit: int = 20) -> list:
    """The chat's newest messages, oldest first."""
    return _call("GET", f"/membrane/chat/messages?limit={limit}").get("messages", []) or []


def _words(row: dict) -> str:
    return (row.get("text") or "").strip() or (row.get("response") or "").strip()


def _is_answer(row: dict, mid: str, sender: str | None) -> bool:
    """Did the seat write this row, or did we?

    Three ways a row is not the answer: it is the very message we posted (its
    id is `mid`); nobody is named as its sender (a client post -- and we are
    the client, so that is our echo, not the seat's reply); or a sender is
    pinned with TOKESCORE_SEAT_SENDER and this is somebody else's bubble. The
    seat's words arrive on its reactor's bubble, which names who said them.
    """
    if str(row.get("id")) == mid:
        return False
    who = row.get("sent_by")
    if not who:
        return False
    if sender:
        return who == sender
    return True


def wait_for_answer(mid: str, seen: set, timeout: float, poll: float) -> str:
    """The seat's own message that landed after we spoke: the answer.

    `seen` is the ids the chat held BEFORE the question was posted: the chat is
    a flat list and the seat answers beside the question, so the answer is a
    new id -- and taking any other row (there are older ones) would score last
    task's words against this task's gold.

    "New" is not enough. A chat carries more than the reply: an echo of the
    question, a tool line, a status bubble. Taking the first new row with words
    would score that noise as the answer, so a row only counts when it was not
    written by us (see `_is_answer`) -- the seat speaks on its own bubble, with
    its own sender. TOKESCORE_SEAT_SENDER pins which sender that must be when a
    chat has several voices; unset, any sender but ours is accepted.
    """
    sender = os.environ.get("TOKESCORE_SEAT_SENDER") or None
    deadline = time.monotonic() + timeout
    while True:
        for row in _recent():
            rid = str(row.get("id"))
            if rid in seen or not _is_answer(row, mid, sender):
                continue
            text = _words(row)
            if text:
                return text
        if time.monotonic() >= deadline:
            raise SeatError(f"no answer to message {mid} within {timeout:g}s on {_base()}")
        time.sleep(poll)


def chat_adapter(task: dict, context: str):
    """Ask one bench task of a live seat; hand the bench words AND what was spent.

    The words are the answer; the counts are what this adapter can state: input
    is the body it actually posted, context is the memory it was handed, output
    is a word-count ESTIMATE -- a delivered chat row carries words, an id, a
    sender and a response field, and nothing that names what it cost. Seconds
    are NOT returned on purpose: run_scenario times the call itself, so a
    number here would be ignored, and one that is ignored is a trap for a
    reader. Reporting the tokens changes no score (run_scenario already prefers
    an adapter's counts; the fallback would have computed these same three),
    it only replaces that silent fallback with a stated one.
    """
    question = (task.get("question") or "").strip()
    body = f"{question}\n\n{context.strip()}" if (context or "").strip() else question
    if not body:
        return {"answer": "", "input_tokens": 0, "context_tokens": 0,
                "output_tokens": 0, "counted": "estimate"}
    seen = {str(row.get("id")) for row in _recent()}
    mid = post_message(body)
    words = wait_for_answer(mid, seen, _float("TOKESCORE_SEAT_TIMEOUT_S", 300.0),
                            _float("TOKESCORE_SEAT_POLL_S", 0.5))
    return {
        "answer": words,
        "input_tokens": count_tokens(body),
        "context_tokens": count_tokens(context or ""),
        "output_tokens": count_tokens(words),
        "counted": "estimate",
    }
