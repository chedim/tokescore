"""The live-seat adapter, driven by a stub door (no seat, no network, no model).

What is pinned here: the answer scored is the one the seat produced AFTER the
question -- not an older message that happened to sit in the flat chat -- and a
seat that says nothing raises instead of returning "", because an empty answer
scores a quiet zero and would report a broken seat as an honest one.
"""

import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from tokescore.seat import SeatError, chat_adapter, post_message


class Door:
    """A stub door: a chat with history, an inbox of what it was sent, a reply plan."""

    def __init__(self, history=None, answer=None):
        self.messages = list(history or [])
        self.answer = answer
        self.echo = False
        self.other_voice = None
        self.posted = []
        self.calls = []
        door = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, payload):
                raw = json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                door.calls.append(("GET", self.path))
                self._send(200, {"messages": door.messages, "more": False, "next": None})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                door.calls.append(("POST", self.path, body))
                door.posted.append(body)
                mid = f"{1000 + len(door.posted)}-00000001"
                door.messages.append({"id": mid, "text": body.get("text"), "sent_by": None,
                                      "response": None})
                if door.echo:
                    door.messages.append({"id": mid + "e", "text": "sent: " + body.get("text", ""),
                                          "sent_by": None, "response": None})
                if door.other_voice is not None:
                    door.messages.append({"id": mid + "o", "text": door.other_voice,
                                          "sent_by": "membrama", "response": None})
                if door.answer is not None:
                    door.messages.append({"id": mid + "r", "text": "", "sent_by": "reactor",
                                          "response": door.answer})
                self._send(202, {"id": mid})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        os.environ["TOKESCORE_SEAT_URL"] = self.url
        os.environ["TOKESCORE_SEAT_POLL_S"] = "0.01"
        os.environ["TOKESCORE_SEAT_TIMEOUT_S"] = "1"
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        for name in ("TOKESCORE_SEAT_URL", "TOKESCORE_SEAT_POLL_S", "TOKESCORE_SEAT_TIMEOUT_S"):
            os.environ.pop(name, None)


OLD = {"id": "0001-00000001", "text": "an older message with the answer inside",
       "sent_by": None, "response": None}
TASK = {"id": "h1", "question": "which commit renamed the seat?", "gold": ["9dcb1ed"]}


class SeatAdapterTests(unittest.TestCase):
    def test_the_new_answer_wins_over_older_messages(self):
        with Door(history=[OLD], answer="9dcb1ed renamed it") as door:
            self.assertEqual(chat_adapter(TASK, "9dcb1ed")["answer"], "9dcb1ed renamed it")
            self.assertEqual(len(door.posted), 1)

    def test_question_and_context_are_one_message(self):
        with Door(answer="x") as door:
            chat_adapter(TASK, "Commit 9dcb1ed renamed it")["answer"]
            text = door.posted[0]["text"]
            self.assertIn("which commit renamed the seat?", text)
            self.assertIn("Commit 9dcb1ed renamed it", text)

    def test_no_context_asks_the_question_alone(self):
        with Door(answer="x") as door:
            chat_adapter(TASK, "")["answer"]
            self.assertEqual(door.posted[0]["text"], "which commit renamed the seat?")

    def test_a_silent_seat_raises_instead_of_scoring_zero(self):
        with Door() as door:
            os.environ["TOKESCORE_SEAT_TIMEOUT_S"] = "0.2"
            with self.assertRaises(SeatError):
                chat_adapter(TASK, "")["answer"]
            self.assertEqual(len(door.posted), 1)

    def test_an_unreachable_seat_raises_with_the_url_in_it(self):
        os.environ["TOKESCORE_SEAT_URL"] = "http://127.0.0.1:1"
        try:
            with self.assertRaises(SeatError) as caught:
                post_message("question")
            self.assertIn("127.0.0.1:1", str(caught.exception))
        finally:
            os.environ.pop("TOKESCORE_SEAT_URL", None)

    def test_an_answer_in_the_response_field_counts_too(self):
        """The seat's own bubble carries `response`, not `text`: both are words."""
        with Door(answer="9dcb1ed") as door:
            self.assertEqual(chat_adapter(TASK, "")["answer"], "9dcb1ed")
            self.assertEqual(door.posted[0]["text"], "which commit renamed the seat?")

    def test_noise_before_the_reply_is_not_the_answer(self):
        """A status/tool/echo bubble lands first; the seat's own bubble is the answer.

        This is the case a real chat hits: the reactor's bubble carries the
        words, and anything the client-side echo prints must not be scored.
        """
        with Door(history=[OLD], answer="9dcb1ed renamed it") as door:
            door.echo = True  # the stub echoes the question before the reply
            self.assertEqual(chat_adapter(TASK, "9dcb1ed")["answer"], "9dcb1ed renamed it")

    def test_a_second_voice_is_skipped_when_the_sender_is_pinned(self):
        """With TOKESCORE_SEAT_SENDER set, only that sender's bubble counts."""
        with Door(history=[OLD], answer="9dcb1ed renamed it") as door:
            door.other_voice = "a helper line that is not the answer"
            os.environ["TOKESCORE_SEAT_SENDER"] = "reactor"
            try:
                self.assertEqual(chat_adapter(TASK, "")["answer"], "9dcb1ed renamed it")
            finally:
                os.environ.pop("TOKESCORE_SEAT_SENDER", None)

    def test_the_adapter_reports_counts_and_no_clock(self):
        """Tokens are stated; seconds are the bench's own business.

        run_scenario times the call itself and ignores a returned clock, so a
        "seconds" key here would be read as a number that counted and never
        did.
        """
        with Door(answer="9dcb1ed renamed it") as door:
            out = chat_adapter(TASK, "9dcb1ed")
            self.assertEqual(out["answer"], "9dcb1ed renamed it")
            self.assertEqual(out["counted"], "estimate")
            self.assertNotIn("seconds", out)
            self.assertGreater(out["input_tokens"], out["output_tokens"])
            self.assertGreater(out["input_tokens"], out["context_tokens"])

    def test_the_history_limit_is_what_the_route_is_asked_for(self):
        with Door(answer="x") as door:
            chat_adapter(TASK, "")["answer"]
            self.assertTrue(any(path.startswith("/membrane/chat/messages")
                                for _, path in ((c[0], c[1]) for c in door.calls)))


if __name__ == "__main__":
    unittest.main()
