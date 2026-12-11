"""Tests for the memory benchmark harness."""

import unittest
from pathlib import Path

from tokescore.bench import (extractive_adapter, load_adapter, load_scenario,
                             quality, report, run_scenario)

SCENARIO = Path(__file__).resolve().parents[1] / "scenarios" / "memory_selftest.json"
HISTORY = Path(__file__).resolve().parents[1] / "scenarios" / "tokescore_history.json"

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


class HistoryScenarioTests(unittest.TestCase):
    """The second scenario comes from this project's own history, not invented trivia."""

    def test_history_scenario_loads_with_questions_and_gold(self):
        scenario = load_scenario(HISTORY)
        self.assertGreaterEqual(len(scenario["tasks"]), 5)
        for task in scenario["tasks"]:
            self.assertTrue(task["question"])
            self.assertTrue(task["gold"])
            self.assertIn("memory", task)
            self.assertEqual(task["baseline"], "")

    def test_history_questions_do_not_pin_moving_numbers(self):
        """A question whose gold is a count rots: the suite grows, the answer does not."""
        scenario = load_scenario(HISTORY)
        for task in scenario["tasks"]:
            for gold in task["gold"]:
                self.assertFalse(gold.strip().isdigit(),
                                 f"{task['id']} pins a count that drifts: {gold!r}")

    def test_memory_answers_history_questions_and_no_memory_does_not(self):
        scenario = load_scenario(HISTORY)
        memory = run_scenario(scenario, extractive_adapter, "memory", "memory")
        baseline = run_scenario(scenario, extractive_adapter, "baseline", "no-memory")
        self.assertTrue(memory.passed)
        self.assertEqual(baseline.score, 0.0)
        self.assertEqual(memory.mean_quality, 1.0)


class AdapterLoadingTests(unittest.TestCase):
    """A runner plugs in by dotted path, so no fork is needed to score one."""

    def test_dotted_path_returns_the_adapter(self):
        self.assertIs(load_adapter("tokescore.bench:extractive_adapter"), extractive_adapter)

    def test_unknown_adapter_is_a_clear_error(self):
        with self.assertRaises(ValueError):
            load_adapter("tokescore.bench:nope")
        with self.assertRaises(ValueError):
            load_adapter("no_such_module:adapter")

    def test_cli_runs_with_an_explicit_adapter_path(self):
        import io, contextlib, tempfile
        from tokescore.bench import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main([str(HISTORY), "--adapter", "tokescore.bench:extractive_adapter"])
        self.assertEqual(rc, 0)
        self.assertIn("tokescore-history", out.getvalue())

    def test_cli_turns_a_failing_adapter_into_a_line_and_exit_1(self):
        """A dead door is not a traceback: it is one line a wrapper can read.

        Exit 1 is the run telling the truth about a runner that failed, and it
        is distinct from the 2 that names a bad scenario or adapter path.
        """
        import io, contextlib, sys, types
        from tokescore.bench import main
        mod = types.ModuleType("broken_runner_for_test")

        def broken(task, context):
            raise RuntimeError("127.0.0.1:1 is dead")

        mod.adapter = broken
        sys.modules[mod.__name__] = mod
        self.addCleanup(sys.modules.pop, mod.__name__, None)
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = main([str(HISTORY), "--adapter", "broken_runner_for_test:adapter"])
        self.assertEqual(rc, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("broken_runner_for_test:adapter failed", err.getvalue())
        self.assertIn("127.0.0.1:1 is dead", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())


class BaselineAdapterTests(unittest.TestCase):
    """The no-memory run may be handed its own adapter.

    A runner whose OWN state differs between the two runs cannot be measured
    by one callable: the same seat answers both runs out of what it kept. One
    extra argument is the whole fix, and one adapter still means one adapter.
    """

    def test_no_baseline_adapter_is_exactly_the_old_behaviour(self):
        scenario = load_scenario(SCENARIO)
        implicit = report(scenario, extractive_adapter)
        explicit = report(scenario, extractive_adapter, baseline_adapter=None)
        # Seconds are wall clock, and two runs never tick the same: the
        # promise is that the same adapter is used and every COUNTED number
        # is identical, not that the clock repeats itself.
        def counted(x):
            """Everything but the wall clock: seconds are not reproducible."""
            if isinstance(x, dict):
                return {k: counted(v) for k, v in x.items() if "seconds" not in k}
            if isinstance(x, list):
                return [counted(v) for v in x]
            return x
        self.assertIn("seconds_delta", implicit["delta"])
        self.assertIn("seconds_delta", explicit["delta"])
        self.assertEqual(counted(implicit), counted(explicit))

    def test_a_baseline_adapter_is_used_for_the_no_memory_run(self):
        scenario = load_scenario(SCENARIO)
        rep = report(scenario, extractive_adapter, 1.0, "memory", "baseline",
                     0.0, 0.0, EMPTY)
        self.assertGreater(rep["memory"]["mean_quality"], 0.0)
        self.assertEqual(rep["baseline"]["mean_quality"], 0.0)
        self.assertEqual(rep["baseline"]["score"], 0.0)

    def test_the_baseline_adapter_own_counts_are_kept(self):
        scenario = {"name": "counts", "tasks": [
            {"id": "r1", "question": "which commit renamed the seat?",
             "gold": ["9dcb1ed"], "memory": "the rename is 9dcb1ed", "baseline": ""}]}

        def counter(task, context):
            return {"answer": "9dcb1ed", "input_tokens": 42, "output_tokens": 7,
                    "context_tokens": 0, "seconds": 1.0}

        rep = report(scenario, extractive_adapter, 1.0, "memory", "baseline",
                     0.0, 0.0, counter)
        self.assertEqual(rep["baseline"]["input_tokens"], 42)
        self.assertEqual(rep["baseline"]["output_tokens"], 7)

    def test_cli_takes_a_second_adapter_path(self):
        import contextlib, io
        from tokescore.bench import main
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = main([str(SCENARIO), "--adapter", "tokescore.bench:extractive_adapter",
                       "--baseline-adapter", "tokescore.bench:extractive_adapter"])
        self.assertEqual(rc, 0)
        self.assertIn("mean quality", out.getvalue())

if __name__ == "__main__":
    unittest.main()
