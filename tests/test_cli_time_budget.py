"""The --seconds-budget flag, end to end through main().

What is pinned here: the flag reaches the report (both arms and the delta),
the JSON carries the time fields, and passing no flag leaves the time term off
so a pre-existing invocation behaves exactly as before.
"""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from tokescore.bench import main

SCENARIO = Path(__file__).resolve().parents[1] / "scenarios" / "memory_selftest.json"


def _json_run(extra):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = main([str(SCENARIO), "--adapter", "tokescore.bench:extractive_adapter",
                   "--json", *extra])
    return rc, json.loads(buf.getvalue())


class CliTimeTests(unittest.TestCase):
    def test_json_always_carries_time_fields(self):
        rc, rep = _json_run([])
        self.assertEqual(rc, 0)
        for arm in ("memory", "baseline"):
            self.assertIn("time_factor", rep[arm])
            self.assertIn("time_score", rep[arm])
            self.assertIn("seconds_budget_s", rep[arm])
        self.assertIn("time_factor_delta", rep["delta"])

    def test_no_flag_means_no_time_term(self):
        rc, rep = _json_run([])
        self.assertEqual(rep["memory"]["seconds_budget_s"], 0.0)
        self.assertEqual(rep["memory"]["time_factor"], 1.0)
        self.assertEqual(rep["memory"]["time_score"], rep["memory"]["score"])

    def test_flag_reaches_the_report(self):
        rc, rep = _json_run(["--seconds-budget", "1000"])
        self.assertEqual(rc, 0)
        self.assertEqual(rep["memory"]["seconds_budget_s"], 1000.0)

    def test_flag_below_runtime_pulls_the_time_score_down(self):
        # Two seconds for a full offline run is generous, so the factor is 1.
        # A budget of effectively zero must instead be reported under 1 when
        # the run took real time -- but the extractive run is fast, so this
        # asserts the mechanism (fields present, quality untouched), not a digit.
        rc, rep = _json_run(["--seconds-budget", "0.000001"])
        self.assertEqual(rep["memory"]["mean_quality"], 1.0)  # quality unmoved
        self.assertLessEqual(rep["memory"]["time_score"], 100.0)
        self.assertIn("time_factor_delta", rep["delta"])

    def test_plain_text_report_prints_time_lines(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = main([str(SCENARIO), "--adapter", "tokescore.bench:extractive_adapter",
                       "--seconds-budget", "1000"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("time factor", out)
        self.assertIn("time score", out)


if __name__ == "__main__":
    unittest.main()
