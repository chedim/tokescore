"""The CI contract, written before the workflow existed.

19 tests pass only when someone remembers to run them. These tests say what
"green" has to mean: an automated runner executes the whole suite on every
push and pull request, across the Pythons the project claims to support.
"""

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow_text() -> str:
    files = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
    if not files:
        raise AssertionError(
            "no CI workflow found: the suite is only green when a human runs it"
        )
    return "\n".join(f.read_text(encoding="utf-8") for f in files)


class ContinuousIntegrationTests(unittest.TestCase):
    def test_a_workflow_file_exists(self):
        files = sorted(WORKFLOWS.glob("*.yml")) + sorted(WORKFLOWS.glob("*.yaml"))
        self.assertTrue(files, "expected a workflow under .github/workflows/")

    def test_workflow_triggers_on_push_and_pull_request(self):
        header = workflow_text().split("jobs:")[0]
        self.assertIn("push", header)
        self.assertIn("pull_request", header)

    def test_workflow_runs_the_real_suite(self):
        text = workflow_text()
        self.assertTrue(
            re.search(r"pytest", text) or re.search(r"unittest discover", text),
            "the workflow must actually run the tests, not just install them",
        )

    def test_workflow_matrix_covers_supported_pythons(self):
        text = workflow_text()
        self.assertIn("3.10", text, "pyproject claims >=3.10, so CI must prove it")
        self.assertIn("3.14", text, "the local venv runs 3.14, so CI must prove it")

    def test_workflow_replays_every_shipped_scenario(self):
        text = workflow_text()
        for scenario in sorted((ROOT / "scenarios").glob("*.json")):
            self.assertIn(
                f"scenarios/{scenario.name}", text,
                f"CI must re-run {scenario.name}: a scenario nobody re-runs rots",
            )

    def test_workflow_fails_the_build_on_test_failure(self):
        text = workflow_text()
        self.assertNotIn("continue-on-error: true", text)
        self.assertNotIn("|| true", text)


if __name__ == "__main__":
    unittest.main()
