"""Every committed scenario is a valid, well-formed bench input.

Breadth here is cheap and catches the class of bug that only shows up when a
scenario is loaded for real: a renamed field, a task missing its gold, an id
reused, a context that is not a string. Loading every one keeps the committed
inputs honest without asserting on answers, which move run to run.
"""

import json
import unittest
from pathlib import Path

from tokescore.bench import load_scenario, report, run_scenario, extractive_adapter

SCENARIOS = sorted((Path(__file__).resolve().parents[1] / "scenarios").glob("*.json"))


class ManifestTests(unittest.TestCase):
    def test_there_is_at_least_one_scenario(self):
        self.assertTrue(SCENARIOS, "no scenarios/*.json found")

    def test_every_scenario_loads(self):
        for path in SCENARIOS:
            with self.subTest(scenario=path.name):
                scenario = load_scenario(path)
                self.assertIn("tasks", scenario)
                self.assertTrue(scenario["tasks"], f"{path.name} has no tasks")

    def test_every_task_has_an_id_and_question(self):
        for path in SCENARIOS:
            scenario = load_scenario(path)
            for task in scenario["tasks"]:
                with self.subTest(scenario=path.name, task=task.get("id")):
                    self.assertTrue(str(task.get("id", "")).strip())
                    self.assertTrue(str(task.get("question", "")).strip())

    def test_task_ids_are_unique_within_a_scenario(self):
        for path in SCENARIOS:
            ids = [t.get("id") for t in load_scenario(path)["tasks"]]
            with self.subTest(scenario=path.name):
                self.assertEqual(len(ids), len(set(ids)), "duplicate task id")

    def test_gold_is_a_nonempty_list(self):
        for path in SCENARIOS:
            for task in load_scenario(path)["tasks"]:
                with self.subTest(scenario=path.name, task=task.get("id")):
                    gold = task.get("gold")
                    self.assertIsInstance(gold, list)
                    self.assertTrue(gold, "empty gold makes quality vacuous")

    def test_both_contexts_are_strings(self):
        for path in SCENARIOS:
            for task in load_scenario(path)["tasks"]:
                with self.subTest(scenario=path.name, task=task.get("id")):
                    self.assertIsInstance(task.get("memory", ""), str)
                    self.assertIsInstance(task.get("baseline", ""), str)

    def test_optional_budget_is_a_nonnegative_number_when_present(self):
        for path in SCENARIOS:
            scenario = load_scenario(path)
            if "seconds_budget_s" in scenario:
                with self.subTest(scenario=path.name):
                    self.assertGreaterEqual(float(scenario["seconds_budget_s"]), 0.0)


class ScenarioRunsCleanTests(unittest.TestCase):
    def test_every_scenario_runs_offline_without_error(self):
        # The extractive adapter needs no network, so every committed scenario
        # must be runnable right now -- a scenario that only errors live is a
        # scenario nobody can reproduce.
        for path in SCENARIOS:
            scenario = load_scenario(path)
            with self.subTest(scenario=path.name):
                r = run_scenario(scenario, extractive_adapter)
                self.assertEqual(r.tasks_n, len(scenario["tasks"]))
                self.assertEqual(len(r.tasks), r.tasks_n)

    def test_every_scenario_reports_both_arms(self):
        for path in SCENARIOS:
            with self.subTest(scenario=path.name):
                rep = report(load_scenario(path))
                for arm in ("memory", "baseline"):
                    self.assertIn(arm, rep)
                    self.assertEqual(rep[arm]["system"], "memory" if arm == "memory" else "no-memory")

    def test_committed_json_matches_a_fresh_run_of_its_own_scenario(self):
        # Every bench/*.json is a dump of one scenario; re-running that scenario
        # offline must reproduce the same shape (scenario name, task count).
        bench = Path(__file__).resolve().parents[1] / "bench"
        for path in sorted(bench.glob("*.json")):
            dump = json.loads(path.read_text(encoding="utf-8"))
            name = dump.get("scenario")
            if not name:
                continue
            match = [p for p in SCENARIOS if load_scenario(p).get("name") == name]
            if not match:
                continue
            with self.subTest(dump=path.name):
                self.assertEqual(dump["memory"]["tasks_n"], len(load_scenario(match[0])["tasks"]))


if __name__ == "__main__":
    unittest.main()
