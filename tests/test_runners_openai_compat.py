"""One stub door proves the openai_compat driver: it posts what a door expects,
returns the words, and hands the bench the counts the provider billed.

No network and no key: the door here is a local http.server, so what a real
provider would break is only the wire, not the shape.
"""

import json
import os
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

from tokescore.bench import run_scenario
from tokescore.runners import RunnerError, chat_adapter


class _Door(BaseHTTPRequestHandler):
    reply = {}
    seen = None

    def do_POST(self):  # noqa: N802 - http.server's name
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        type(self).seen = {
            "path": self.path,
            "auth": self.headers.get("Authorization"),
            "payload": json.loads(body or b"{}"),
        }
        data = json.dumps(type(self).reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):  # keep the test output clean
        pass


class OpenaiCompatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), _Door)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self._env = dict(os.environ)
        os.environ["TOKESCORE_OPENAI_URL"] = self.url
        os.environ["TOKESCORE_OPENAI_MODEL"] = "stub-model"
        os.environ.pop("TOKESCORE_OPENAI_KEY", None)
        _Door.seen = None
        _Door.reply = {
            "choices": [{"message": {"content": "Paris"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 7, "completion_tokens": 2, "total_tokens": 9},
        }

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._env)

    # --- what goes out -------------------------------------------------
    def test_posts_the_question_and_the_context_to_chat_completions(self):
        answer = chat_adapter({"id": "t1", "question": "Capital of France?"}, "memory says Lyon")
        self.assertEqual(answer["answer"], "Paris")
        seen = _Door.seen
        self.assertEqual(seen["path"], "/v1/chat/completions")
        self.assertEqual(seen["payload"]["model"], "stub-model")
        user = seen["payload"]["messages"][-1]
        self.assertEqual(user["role"], "user")
        self.assertIn("Capital of France?", user["content"])
        self.assertIn("memory says Lyon", user["content"])
        self.assertIsNone(seen["auth"], "no key must mean no Authorization header")

    def test_the_key_is_a_bearer_token_when_it_is_set(self):
        os.environ["TOKESCORE_OPENAI_KEY"] = "sk-stub"
        chat_adapter({"question": "q"}, "")
        self.assertEqual(_Door.seen["auth"], "Bearer sk-stub")

    def test_a_system_message_is_sent_only_when_asked_for(self):
        chat_adapter({"question": "q"}, "")
        self.assertEqual(len(_Door.seen["payload"]["messages"]), 1)
        os.environ["TOKESCORE_OPENAI_SYSTEM"] = "be terse"
        chat_adapter({"question": "q"}, "")
        self.assertEqual(_Door.seen["payload"]["messages"][0],
                         {"role": "system", "content": "be terse"})

    # --- what comes back -----------------------------------------------
    def test_the_providers_counts_win_over_our_estimate(self):
        self.assertEqual(chat_adapter({"question": "q"}, "")["input_tokens"], 7)
        answer = chat_adapter({"question": "q"}, "")
        self.assertEqual(answer["output_tokens"], 2)

    def test_a_door_without_usage_leaves_the_bench_to_estimate(self):
        _Door.reply = {"choices": [{"message": {"content": "Paris"}}]}
        answer = chat_adapter({"question": "q"}, "")
        self.assertEqual(answer, {"answer": "Paris"})

    def test_typed_content_parts_are_joined(self):
        _Door.reply = {"choices": [{"message": {"content": [{"text": "Pa"}, {"text": "ris"}]}}]}
        self.assertEqual(chat_adapter({"question": "q"}, "")["answer"], "Paris")

    # --- failures are loud ---------------------------------------------
    def test_an_empty_answer_raises_instead_of_scoring_zero(self):
        _Door.reply = {"choices": [{"message": {"content": "  "}, "finish_reason": "content_filter"}]}
        with self.assertRaises(RunnerError) as caught:
            chat_adapter({"question": "q"}, "")
        self.assertIn("content_filter", str(caught.exception))

    def test_no_choices_raises(self):
        _Door.reply = {"error": {"message": "bad key"}}
        with self.assertRaises(RunnerError):
            chat_adapter({"question": "q"}, "")

    def test_a_missing_model_is_an_error_not_a_default(self):
        os.environ.pop("TOKESCORE_OPENAI_MODEL", None)
        with self.assertRaises(RunnerError) as caught:
            chat_adapter({"question": "q"}, "")
        self.assertIn("TOKESCORE_OPENAI_MODEL", str(caught.exception))

    def test_a_dead_door_raises_with_the_url_in_it(self):
        os.environ["TOKESCORE_OPENAI_URL"] = "http://127.0.0.1:1/v1"
        os.environ["TOKESCORE_OPENAI_TIMEOUT_S"] = "2"
        with self.assertRaises(RunnerError) as caught:
            chat_adapter({"question": "q"}, "")
        self.assertIn("127.0.0.1:1", str(caught.exception))

    # --- and the whole point: it scores --------------------------------
    def test_the_scored_run_uses_the_counters_the_door_reported(self):
        scenario = {"tasks": [{"id": "t1", "question": "Capital?", "gold": ["Paris"],
                               "context": ""}]}
        result = run_scenario(scenario, chat_adapter)
        self.assertEqual(result.tasks[0].answer, "Paris")
        self.assertEqual(result.input_tokens, 7)
        self.assertEqual(result.output_tokens, 2)
        self.assertEqual(result.mean_quality, 1.0)


if __name__ == "__main__":
    unittest.main()
