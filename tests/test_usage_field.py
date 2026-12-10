"""A live runner's own token counts win over our estimate.

The offer is that any runner can be scored, and the numbers that matter to a
real one are the tokens its provider actually billed, not our word count. So an
adapter may return a dict: the answer plus usage. If it reports counts we use
them; if it does not, we fall back to the estimator and say so by just working.

What is pinned:
 * a dict answer is still scored on its text, not on its keys;
 * reported input/output/context tokens are the ones that get summed;
 * a string-returning adapter is unaffected, so nothing above it moves;
 * a nonsense count (negative, None, a bool) falls back instead of exploding.
"""

import unittest

from tokescore.bench import _split_answer, _tokens, run_scenario


SCENARIO = {
    "name": "usage",
    "tasks": [
        {"id": "t1", "question": "What is the capital of France?",
         "context": "France is a country.",
         "gold": ["Paris is the capital of France"]},
    ],
}


def _reported(task, context):
    return {"answer": "Paris is the capital of France",
            "input_tokens": 1234, "output_tokens": 56, "context_tokens": 789}


def _plain(task, context):
    return "Paris is the capital of France"


def _lying(task, context):
    return {"answer": "Paris is the capital of France",
            "input_tokens": -5, "output_tokens": None, "context_tokens": True}


class SplitAnswerTest(unittest.TestCase):

    def test_plain_string_has_no_usage(self):
        self.assertEqual(_split_answer("hello"), ("hello", None))

    def test_dict_answer_keeps_its_usage(self):
        text, usage = _split_answer({"answer": "hi", "output_tokens": 3})
        self.assertEqual(text, "hi")
        self.assertEqual(usage["output_tokens"], 3)

    def test_text_key_is_the_answer_too(self):
        self.assertEqual(_split_answer({"text": "hi"})[0], "hi")

    def test_none_answer_is_empty(self):
        self.assertEqual(_split_answer(None), ("", None))

    def test_tokens_falls_back_on_nonsense(self):
        self.assertEqual(_tokens({"input_tokens": -1}, "input_tokens", 7), 7)
        self.assertEqual(_tokens({"input_tokens": None}, "input_tokens", 7), 7)
        self.assertEqual(_tokens({"input_tokens": True}, "input_tokens", 7), 7)
        self.assertEqual(_tokens(None, "input_tokens", 7), 7)

    def test_tokens_uses_reported_number(self):
        self.assertEqual(_tokens({"input_tokens": 0}, "input_tokens", 7), 0)


class ReportedUsageTest(unittest.TestCase):

    def test_reported_counts_are_the_ones_totalled(self):
        result = run_scenario(SCENARIO, _reported)
        self.assertEqual(result.input_tokens, 1234)
        self.assertEqual(result.output_tokens, 56)
        self.assertEqual(result.context_tokens, 789)

    def test_reported_answer_is_scored(self):
        result = run_scenario(SCENARIO, _reported)
        self.assertEqual(result.mean_quality, 1.0)
        self.assertEqual(result.tasks[0].answer, "Paris is the capital of France")

    def test_plain_adapter_is_unchanged(self):
        result = run_scenario(SCENARIO, _plain)
        # "France is a country." -> four words, counted the same way as before
        self.assertEqual(result.context_tokens, 4)
        self.assertGreater(result.input_tokens, result.context_tokens)
        self.assertEqual(result.mean_quality, 1.0)

    def test_bad_counts_fall_back_to_the_estimate(self):
        good = run_scenario(SCENARIO, _plain)
        lying = run_scenario(SCENARIO, _lying)
        self.assertEqual(lying.input_tokens, good.input_tokens)
        self.assertEqual(lying.output_tokens, good.output_tokens)


if __name__ == "__main__":
    unittest.main()
