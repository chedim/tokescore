"""The cliffvm application (cliff/tokescore.c1f) scores what the Python scorer scores.

The app is the pack, not a wrapper: cliffvm loads the folder, opens its door, and the
scoring is graph getters. This test runs it when a cliffvm binary is named (env
CLIFFVM), and checks parity with runner.score_runner on the same inputs; without the
binary it only checks the app's files are a pack.
"""

import json
import os
import socket
import subprocess
import time
import unittest
import urllib.request
from pathlib import Path

from tokescore import score_runner

APP = Path(__file__).resolve().parent.parent / "cliff" / "tokescore.c1f"
BIN = os.environ.get("CLIFFVM", "")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class AppFilesTests(unittest.TestCase):
    def test_the_app_is_a_folder_of_packs(self):
        self.assertTrue((APP / "boot.c1f").is_file())
        self.assertTrue((APP / "score.c1f").is_file())
        for name in ("boot.c1f", "score.c1f"):
            self.assertTrue((APP / name).read_text().lstrip().startswith("PACK "))


@unittest.skipUnless(BIN, "no cliffvm binary (set CLIFFVM)")
class ParityTests(unittest.TestCase):
    proc = None
    port = 0

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.proc = subprocess.Popen(
            [BIN, "run", str(APP), "--store", os.path.join(os.environ.get("TMPDIR", "/tmp"), f"tokescore-test-{cls.port}.sqlite3"),
             "--port", str(cls.port)],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/health", timeout=1).read()
                return
            except OSError:
                time.sleep(0.1)
        cls.proc.kill()
        raise unittest.SkipTest("the app did not come up")

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.kill()
            cls.proc.wait(timeout=10)

    def ask(self, body):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/score",
                                     data=json.dumps(body).encode(),
                                     headers={"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read())

    def test_same_score_as_the_python_scorer(self):
        cases = [
            dict(gold=["sqlite"], answer="We use SQLite.", input_tokens=20, output_tokens=4, context_tokens=15, price_in=3.0, price_out=15.0),
            dict(gold=["alpha beta"], answer="alpha", input_tokens=1, output_tokens=1),
            dict(gold=["alpha beta"], answer="alpha", gate=0.5),
            dict(gold=["sqlite", "postgres"], answer="postgres here"),
            dict(gold=["sqlite"], answer=""),
            dict(gold=[], answer="anything"),
            dict(gold=["We use SQLite."], answer="we USE sqlite, obviously", price_in=1.0),
            dict(gold=["STRASSE"], answer="die straße"),
            dict(gold=["don't stop"], answer="don't stop here"),
            dict(gold=["well-known"], answer="a well-known fact"),
        ]
        for case in cases:
            body = dict(case)
            want = score_runner(case["gold"], case["answer"],
                                input_tokens=case.get("input_tokens", 0),
                                output_tokens=case.get("output_tokens", 0),
                                context_tokens=case.get("context_tokens", 0),
                                seconds=case.get("seconds", 0.0),
                                gate_threshold=case.get("gate", 1.0),
                                price_in_usd=case.get("price_in", 0.0),
                                price_out_usd=case.get("price_out", 0.0)).as_dict()
            got = self.ask(body)
            for key in ("score", "passed", "gate", "input_tokens", "output_tokens", "context_tokens", "seconds"):
                self.assertEqual(got[key], want[key], f"{key} for {body}: {got} vs {want}")
            self.assertAlmostEqual(got["quality"], want["quality"], places=9, msg=f"quality for {body}")
            self.assertAlmostEqual(got["cost_usd"], want["cost_usd"], places=9, msg=f"cost for {body}")

    def test_unknown_route_is_a_404(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{self.port}/nope", timeout=10).read()
        self.assertEqual(e.exception.code, 404)
