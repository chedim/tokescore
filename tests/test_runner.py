"""The runner scorer: quality behind a gate, resources beside it."""

import unittest

from tokescore import (DEFAULT_GATE, RunnerScore, count_tokens, gate, quality,
                       score_runner)


class CountTokensTests(unittest.TestCase):
    def test_counts_unicode_word_tokens(self):
        self.assertEqual(count_tokens("one two three"), 3)
        self.assertEqual(count_tokens("  "), 0)
        self.assertEqual(count_tokens("naive cafe"), 2)

    def test_rejects_non_text(self):
        with self.assertRaises(TypeError):
            count_tokens(None)


class QualityTests(unittest.TestCase):
    def test_empty_gold_is_trivially_answered(self):
        self.assertEqual(quality([], "anything"), 1.0)

    def test_answer_must_carry_the_gold_terms(self):
        self.assertEqual(quality(["sqlite"], "We use SQLite."), 1.0)
        self.assertAlmostEqual(quality(["alpha beta"], "alpha"), 0.5)

    def test_empty_answer_earns_nothing(self):
        self.assertEqual(quality(["sqlite"], ""), 0.0)

    def test_gold_is_any_of(self):
        self.assertEqual(quality(["sqlite", "postgres"], "postgres here"), 1.0)


class GateTests(unittest.TestCase):
    def test_default_gate_demands_a_full_answer(self):
        self.assertEqual(DEFAULT_GATE, 1.0)

    def test_below_the_gate_is_a_failure(self):
        self.assertFalse(gate(0.5))
        self.assertFalse(gate(0.5, 0.9))

    def test_at_or_above_the_gate_passes(self):
        self.assertTrue(gate(1.0))
        self.assertTrue(gate(0.95, 0.9))


class RunnerScoreTests(unittest.TestCase):
    def test_a_full_answer_scores_a_hundred(self):
        result = score_runner(["sqlite"], "SQLite", input_tokens=20,
                            output_tokens=1, context_tokens=15)
        self.assertIsInstance(result, RunnerScore)
        self.assertAlmostEqual(result.score, 100.0)
        self.assertTrue(result.passed)
        self.assertEqual(result.context_tokens, 15)

    def test_cheap_and_wrong_scores_zero(self):
        result = score_runner(["sqlite"], "", input_tokens=1, output_tokens=0,
                            context_tokens=0)
        self.assertEqual(result.output_tokens, 0)
        self.assertEqual(result.quality, 0.0)
        self.assertEqual(result.score, 0.0)
        self.assertFalse(result.passed)

    def test_half_an_answer_scores_zero_by_default(self):
        half = score_runner(["alpha beta"], "alpha", input_tokens=1,
                          output_tokens=1, context_tokens=0)
        self.assertAlmostEqual(half.quality, 0.5)
        self.assertEqual(half.score, 0.0)
        lowered = score_runner(["alpha beta"], "alpha", input_tokens=1,
                             output_tokens=1, context_tokens=0, gate_threshold=0.5)
        self.assertEqual(lowered.score, 50.0)

    def test_resources_are_reported_beside_the_score(self):
        result = score_runner(["a"], "a", input_tokens=1_000_000, output_tokens=1,
                            context_tokens=0, seconds=0.5,
                            price_in_usd=1.0, price_out_usd=2.0)
        self.assertAlmostEqual(result.cost_usd, 1.000002)
        self.assertEqual(result.seconds, 0.5)
        self.assertEqual(result.score, 100.0)

    def test_a_silent_runner_scores_nothing(self):
        self.assertEqual(score_runner(["a"], "", context_tokens=0).cost_usd, 0.0)

    def test_as_dict_exposes_every_component(self):
        data = score_runner(["a"], "a", input_tokens=1, output_tokens=1,
                          context_tokens=0).as_dict()
        for key in ("score", "passed", "gate", "quality", "input_tokens",
                    "output_tokens", "context_tokens", "seconds", "cost_usd"):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main()
