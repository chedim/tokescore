"""Adapters that let tokescore score a runner it did not write.

Every provider driver here is one function with the bench's shape
(adapter(task, context) -> answer text or a dict with usage), configured by the
environment, with no dependency added to the package. A driver is a line, not a
class: if a provider speaks a shape we already know, a second driver is a
constant, not a file.

What ships:
  openai_compat  -- any /v1/chat/completions door: OpenAI, Groq, Together,
                    OpenRouter, Ollama, vLLM, LM Studio. One module, many names.

A driver we have no test for is not shipped: the shape of the answer is pinned
by a stub door in tests/, so what a real key would break is only the network.
"""

from .openai_compat import RunnerError, chat_adapter  # noqa: F401

__all__ = ["RunnerError", "chat_adapter"]
