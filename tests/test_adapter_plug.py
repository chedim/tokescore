"""The plug-in door: a runner from outside this package really does get scored.

The offer standing in the chat is "pass --adapter module:callable and plug your
own runner in". That is a claim about the code, so it gets a test: a callable
that does not live in tokescore, resolved by path, driven by run_scenario, and
scored beside the offline stand-in. If the door ever stops working, this fails
instead of the claim quietly rotting.

What is pinned:
  * load_adapter resolves an OUTSIDE module, not just one of our own;
  * the adapter receives the task dict and the run's context, in that order;
  * whatever it returns is the answer that gets scored (no rewriting);
  * a bad, missing or non-callable path is a ValueError naming the path.
"""

import pathlib
import sys
import tempfile
import textwrap
import unittest

from tokescore.bench import load_adapter, run_scenario

OUTSIDE = textwrap.dedent(
    '''
    calls = []

    def adapter(task, context):
        calls.append((task.get("id"), context))
        # Answer only from the memory context, never from the question: that is
        # what a runner with a memory behind it is supposed to do.
        return context.strip()
    '''
)


class AdapterPlugTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = pathlib.Path(self.tmp.name)
        (root / "myrunner.py").write_text(OUTSIDE, encoding="utf-8")
        sys.path.insert(0, str(root))
        self.addCleanup(sys.path.remove, str(root))
        self.addCleanup(sys.modules.pop, "myrunner", None)

    def scenario(self):
        return {
            "name": "plug-check",
            "tasks": [
                {"id": "p1", "question": "where is the graph stored?",
                 "gold": ["sqlite"], "memory": "The graph is stored in SQLite."},
            ],
        }

    def test_an_outside_adapter_is_resolved_and_run(self):
        adapter = load_adapter("myrunner:adapter")
        result = run_scenario(self.scenario(), adapter, context_key="memory")
        self.assertEqual(result.tasks_n, 1)
        self.assertEqual(result.tasks[0].answer, "The graph is stored in SQLite.")
        self.assertTrue(result.passed, "the outside adapter's answer must clear the gate")
        self.assertEqual(result.score, 100.0)

    def test_the_adapter_sees_the_task_and_the_context_in_order(self):
        adapter = load_adapter("myrunner:adapter")
        run_scenario(self.scenario(), adapter, context_key="memory")
        import myrunner  # resolved by the path we put on sys.path
        self.assertEqual(myrunner.calls, [("p1", "The graph is stored in SQLite.")])

    def test_an_empty_answer_from_an_outside_adapter_scores_zero(self):
        result = run_scenario(self.scenario(), lambda task, context: "", context_key="memory")
        self.assertFalse(result.passed)
        self.assertEqual(result.score, 0.0)

    def test_bad_paths_are_value_errors_naming_the_path(self):
        for path in ("", "myrunner", ":adapter", "no_such_module_here:adapter",
                     "myrunner:missing", "myrunner:calls"):
            with self.subTest(path=path):
                with self.assertRaises(ValueError) as caught:
                    load_adapter(path)
                self.assertIn(path or "module:callable", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
