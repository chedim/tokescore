"""The time dimension: a run's own seconds, scored behind the quality gate.

What is pinned here: seconds are captured for every arm from the start, a
scenario or the CLI may set a wall-clock budget, and the budget yields a time
factor and a time score that sits BESIDE the quality score. The two things
time may never do are open the quality gate (a fast wrong answer is still
zero) and move mean_quality (time is a comparison axis, not a truth axis).
"""

import unittest

from tokescore.bench import compare, quality, report, run_scenario


def _scenario(budget=None, n=3):
    tasks = [
        {"id": f"t{i}", "question": "what db?", "gold": ["sqlite"],
         "memory": "The database is SQLite.", "baseline": ""}
        for i in range(n)
    ]
    scenario = {"name": "time-selftest", "tasks": tasks}
    if budget is not None:
        scenario["seconds_budget_s"] = budget
    return scenario


class GoodAdapter:
    """Always answers, and burns a caller-chosen number of seconds doing it."""

    def __init__(self, seconds=0.0):
        self.seconds = seconds

    def __call__(self, task, context):
        import time
        time.sleep(self.seconds)
        # Answers in BOTH arms: the arm under test here is time, not memory, so
        # quality must stay 1.0 on the memory run and the no-memory run alike.
        return "SQLite"


class TimeCaptureTests(unittest.TestCase):
    def test_seconds_are_captured_without_a_budget(self):
        r = run_scenario(_scenario(), GoodAdapter(0.005))
        self.assertGreater(r.seconds, 0.0)
        self.assertEqual(r.seconds_budget_s, 0.0)

    def test_no_budget_means_no_time_term(self):
        r = run_scenario(_scenario(), GoodAdapter(0.005))
        self.assertEqual(r.time_factor, 1.0)
        self.assertEqual(r.time_score, r.score)

    def test_task_rows_carry_their_own_budget_and_seconds(self):
        r = run_scenario(_scenario(budget=1.0), GoodAdapter(0.002), seconds_budget_s=1.0)
        for row in r.tasks:
            self.assertEqual(row.seconds_budget_s, 1.0)
            self.assertGreaterEqual(row.seconds, 0.0)


class TimeFactorTests(unittest.TestCase):
    def test_within_budget_is_factor_one(self):
        r = run_scenario(_scenario(), GoodAdapter(0.0), seconds_budget_s=10.0)
        self.assertEqual(r.time_factor, 1.0)

    def test_over_budget_is_ratio_less_than_one(self):
        # The adapter sleeps 5ms per task over 3 tasks (~15ms), so a 1ms run
        # budget is genuinely overrun and the factor must fall below 1.
        r = run_scenario(_scenario(), GoodAdapter(0.005), seconds_budget_s=0.001)
        self.assertLess(r.time_factor, 1.0)
        self.assertGreaterEqual(r.time_factor, 0.0)

    def test_factor_is_monotonic_in_budget(self):
        fast = run_scenario(_scenario(), GoodAdapter(0.005), seconds_budget_s=0.001)
        loose = run_scenario(_scenario(), GoodAdapter(0.005), seconds_budget_s=1000.0)
        self.assertLessEqual(fast.time_factor, loose.time_factor)
        self.assertLess(fast.time_factor, loose.time_factor)

    def test_instant_run_never_overruns_a_budget(self):
        # seconds == 0 and a budget set: min(1, budget/seconds) would divide by
        # zero, so the factor must be pinned at 1 rather than crash.
        scenario = {"name": "empty", "tasks": []}
        r = run_scenario(scenario, GoodAdapter(0.0), seconds_budget_s=5.0)
        self.assertEqual(r.time_factor, 1.0)
        self.assertEqual(r.seconds, 0.0)


class GateIndependenceTests(unittest.TestCase):
    def test_time_never_opens_the_gate(self):
        # Right answer, tiny budget: quality_score stays 100, factor < 1, but
        # mean_quality and passed are untouched.
        r = run_scenario(_scenario(), GoodAdapter(0.005), quality_gate=1.0,
                         seconds_budget_s=0.001)
        self.assertTrue(r.passed)
        self.assertEqual(r.score, 100.0)
        self.assertEqual(r.mean_quality, 1.0)
        self.assertLess(r.time_score, 100.0)

    def test_a_fast_wrong_answer_is_still_zero(self):
        class Wrong(GoodAdapter):
            def __call__(self, task, context):
                return "Postgres"  # quality 0 in both arms: the gate must hold at 0

        r = run_scenario(_scenario(), Wrong(0.0), seconds_budget_s=0.001)
        self.assertFalse(r.passed)
        self.assertEqual(r.score, 0.0)
        self.assertEqual(r.time_score, 0.0)
        self.assertIsNot(r.mean_quality, 1.0)

    def test_time_does_not_move_mean_quality(self):
        tight = run_scenario(_scenario(), GoodAdapter(0.005), seconds_budget_s=0.001)
        loose = run_scenario(_scenario(), GoodAdapter(0.005), seconds_budget_s=1000.0)
        self.assertLess(tight.time_factor, loose.time_factor)  # time really differs
        self.assertEqual(tight.mean_quality, loose.mean_quality)  # quality does not


class ReportTests(unittest.TestCase):
    def test_report_reads_the_scenario_budget(self):
        rep = report(_scenario(budget=0.001))
        self.assertEqual(rep["memory"]["seconds_budget_s"], 0.001)
        self.assertIn("time_factor_delta", rep["delta"])
        self.assertIn("time_score_delta", rep["delta"])

    def test_explicit_budget_overrides_the_scenario(self):
        rep = report(_scenario(budget=0.001), seconds_budget_s=999.0)
        self.assertEqual(rep["memory"]["seconds_budget_s"], 999.0)

    def test_compare_reports_time_deltas(self):
        m = run_scenario(_scenario(), GoodAdapter(0.0), seconds_budget_s=0.001)
        b = run_scenario(_scenario(), GoodAdapter(0.0), seconds_budget_s=1000.0)
        d = compare(m, b)
        self.assertIn("time_factor_delta", d)
        self.assertIn("time_score_delta", d)
        self.assertLessEqual(d["time_factor_delta"], 0.0)


class DerivedTableTests(unittest.TestCase):
    def test_old_json_without_time_fields_still_ranks(self):
        # A committed bench dump from before the time term must not break the
        # rankings: rank.py reads time_factor/time_score through .get().
        import importlib.util
        from pathlib import Path

        rank_py = Path(__file__).resolve().parents[1] / "bench" / "rank.py"
        spec = importlib.util.spec_from_file_location("rank", rank_py)
        rank = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rank)
        legacy = {"memory": {"mean_quality": 1.0, "score": 100.0, "passed": True,
                             "input_tokens": 1, "output_tokens": 1, "context_tokens": 1,
                             "seconds": 1.0},
                   "baseline": {"mean_quality": 0.0, "score": 0.0, "passed": False,
                                "input_tokens": 1, "output_tokens": 0, "context_tokens": 0,
                                "seconds": 0.0}}
        r = rank.row(legacy, "memory")
        self.assertEqual(r["tfact"], 1.0)
        self.assertEqual(r["tscore"], 100.0)


if __name__ == "__main__":
    unittest.main()
