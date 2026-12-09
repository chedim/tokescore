"""Tests for the memory benchmark harness."""

import unittest
from pathlib import Path

from tokescore.bench import (extractive_adapter, load_scenario, quality,
                             report, run_scenario)

SCENARIO = Path(__file__).resolve().parents[1] / "scenarios" / "memory_selftest.json"

EMPTY = lambda task, context: ""


class QualityTests(unittest.TestCase):
    def test_empty_gold_is_trivially_satisfied(self):
        self.assertEqual(quality([], "anything"), 1.0)

    def test_all_terms_present(self):
        self.assertEqual(quality(["sqlite"], "We use SQLite."), 1.0)

    def test_partial_terms_and_empty_answer(self):
        self.assertAlmostEqual(quality(["alpha beta"], "alpha"), 0.5)
        self.assertEqual(quality(["sqlite"], ""), 0.0)

    def test_gold_is_any_of(self):
        self.assertEqual(quality(["sqlite", "postgres"], "postgres here"), 1.0)


class AdapterTests(unittest.TestCase):
    def test_picks_the_sentence_matching_the_question(self):
        task = {"question": "which database is used?"}
        context = "Rain fell all morning. The database is SQLite and fast."
        self.assertEqual(extractive_adapter(task, context),
                         "The database is SQLite and fast.")

    def test_empty_context_answers_nothing(self):
        self.assertEqual(extractive_adapter({"question": "why?"}, ""), "")


class ScenarioTests(unittest.TestCase):
    def test_scenario_loads(self):
        scenario = load_scenario(SCENARIO)
        self.assertEqual(len(scenario["tasks"]), 3)

    def test_memory_beats_baseline_and_savings_do_not_pay_for_broken_recall(self):
        scenario = load_scenario(SCENARIO)
        memory = run_scenario(scenario, extractive_adapter, "memory", "memory")
        baseline = run_scenario(scenario, extractive_adapter, "baseline", "no-memory")
        self.assertTrue(memory.passed)
        self.assertFalse(baseline.passed)
        self.assertEqual(baseline.score, 0.0)
        self.assertGreater(memory.score, baseline.score)
        self.assertGreater(memory.mean_quality, baseline.mean_quality)
        self.assertGreater(memory.context_tokens, baseline.context_tokens)

    def test_empty_answers_score_zero_even_with_fewer_tokens(self):
        scenario = load_scenario(SCENARIO)
        silent = run_scenario(scenario, EMPTY, "memory", "silent")
        self.assertEqual(silent.mean_quality, 0.0)
        self.assertEqual(silent.score, 0.0)
        self.assertEqual(silent.output_tokens, 0)

    def test_report_pairs_memory_with_baseline(self):
        rep = report(load_scenario(SCENARIO))
        self.assertEqual(rep["memory"]["scenario"], rep["baseline"]["scenario"])
        self.assertEqual(rep["delta"]["gate_pass"], True)
        self.assertGreater(rep["delta"]["quality_delta"], 0)

    def test_price_columns(self):
        scenario = load_scenario(SCENARIO)
        priced = run_scenario(scenario, extractive_adapter, "memory", "memory",
                              quality_gate=1.0, price_in_usd=1.0, price_out_usd=2.0)
        self.assertGreater(priced.cost_usd, 0.0)


if __name__ == "__main__":
    unittest.main()
