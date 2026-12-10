"""Score any runner that speaks the /v1/chat/completions shape.

One door, many names: OpenAI, Groq, Together, OpenRouter, Ollama, vLLM and LM
Studio all answer the same request and report the same usage block, so one
driver covers them all and no dependency is added to the package -- urllib
from the standard library is enough to post a question.

The adapter's shape is the bench's: (task, context) -> dict carrying the answer
and the counts the provider says it billed. Those counts win over our estimate;
when a door reports no usage we return the answer alone and the bench falls back
to counting words.

Configuration is the environment, so `--adapter tokescore.runners.openai_compat:chat_adapter`
is the whole CLI change:

  TOKESCORE_OPENAI_URL       door base url (default https://api.openai.com/v1)
  TOKESCORE_OPENAI_KEY       bearer token (default: none, for a local door)
  TOKESCORE_OPENAI_MODEL     model name  (required: there is no honest default)
  TOKESCORE_OPENAI_TIMEOUT_S per-task wait (default 120)
  TOKESCORE_OPENAI_SYSTEM    system message (default: none)

Point it at a keyless local door with no TOKESCORE_OPENAI_KEY set, or at a paid
one with a key in the environment -- never in the scenario, which is committed.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

DEFAULT_URL = "https://api.openai.com/v1"


class RunnerError(RuntimeError):
    """The runner did not answer: a transport failure, a refusal, or no text.

    Raised, never swallowed into an empty answer: an empty answer scores zero,
    which would report a broken or unpaid door as a quiet, cheap, honest run.
    """


def _base() -> str:
    return (os.environ.get("TOKESCORE_OPENAI_URL") or DEFAULT_URL).rstrip("/")


def _model() -> str:
    model = (os.environ.get("TOKESCORE_OPENAI_MODEL") or "").strip()
    if not model:
        raise RunnerError("TOKESCORE_OPENAI_MODEL must name a model: this driver has no default")
    return model


def _timeout() -> float:
    try:
        return float(os.environ.get("TOKESCORE_OPENAI_TIMEOUT_S") or 120.0)
    except ValueError as exc:
        raise RunnerError(
            "TOKESCORE_OPENAI_TIMEOUT_S must be a number, got "
            f"{os.environ.get('TOKESCORE_OPENAI_TIMEOUT_S')!r}") from exc


def _messages(task: dict, context: str) -> list[dict]:
    system = (os.environ.get("TOKESCORE_OPENAI_SYSTEM") or "").strip()
    text = task.get("question", "")
    if (context or "").strip():
        text = f"{text}\n\n{context.strip()}"
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": text})
    return messages


def _post(payload: dict, timeout: float) -> dict:
    data = json.dumps(payload).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    key = os.environ.get("TOKESCORE_OPENAI_KEY")
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(_base() + "/chat/completions", data=data,
                                     headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as reply:
            raw = reply.read()
    except urllib.error.HTTPError as exc:
        raise RunnerError(f"POST {request.full_url} -> {exc.code} {exc.read()[:300]!r}") from exc
    except (urllib.error.URLError, OSError) as exc:
        raise RunnerError(f"POST {request.full_url} on {_base()} failed: {exc}") from exc
    try:
        return json.loads(raw or b"{}")
    except ValueError as exc:
        raise RunnerError(f"{_base()} answered no JSON: {raw[:300]!r}") from exc


def _answer(reply: dict) -> str:
    choices = reply.get("choices") or []
    if not choices:
        raise RunnerError(f"no choices in the reply: {str(reply)[:300]}")
    message = choices[0].get("message") or {}
    text = message.get("content") or ""
    if isinstance(text, list):  # some doors return content as typed parts
        text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
    if not str(text).strip():
        raise RunnerError(f"empty answer, finish_reason={choices[0].get('finish_reason')!r}")
    return str(text)


def _counts(reply: dict) -> dict:
    """The counts the door billed, under the bench's names, when it sent them."""
    usage = reply.get("usage") or {}
    if not isinstance(usage, dict):
        return {}
    counts = {}
    if usage.get("prompt_tokens") is not None:
        counts["input_tokens"] = usage.get("prompt_tokens")
    if usage.get("completion_tokens") is not None:
        counts["output_tokens"] = usage.get("completion_tokens")
    return counts


def chat_adapter(task: dict, context: str) -> dict:
    """Ask the configured door one question; return its words and its counts."""
    payload = {"model": _model(), "messages": _messages(task, context)}
    reply = _post(payload, _timeout())
    answer = _answer(reply)
    return {"answer": answer, **_counts(reply)}
