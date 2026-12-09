import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from tokescore import count_tokens, lexical_recall, score
from tokescore.cli import main


class CoreTests(unittest.TestCase):
    def test_counts_unicode_words_not_punctuation(self):
        self.assertEqual(count_tokens("Hello, world! Café 42"), 4)
        self.assertEqual(count_tokens("..."), 0)

    def test_recall_is_case_insensitive_and_multiset_aware(self):
        self.assertEqual(lexical_recall("One one two", "ONE two"), 2 / 3)
        self.assertEqual(lexical_recall("one two", "two two two one"), 1)

    def test_useful_compression_scores_positively(self):
        result = score("the quick brown fox jumps over the lazy dog", "quick fox dog")
        self.assertEqual(result.original_tokens, 9)
        self.assertEqual(result.candidate_tokens, 3)
        self.assertAlmostEqual(result.score, 100 * (2 / 3) * (3 / 9), places=5)

    def test_unchanged_expanded_and_empty_candidates_score_zero(self):
        original = "one two three"
        self.assertEqual(score(original, original).score, 0)
        self.assertEqual(score(original, original + " four").score, 0)
        self.assertEqual(score(original, "").score, 0)
        self.assertEqual(score(original, "!!!").score, 0)
        self.assertEqual(score("", "").score, 0)

    def test_extra_words_cannot_inflate_recall(self):
        result = score("one two three four", "one two extra extra")
        self.assertEqual(result.lexical_recall, 0.5)
        self.assertEqual(result.score, 0)

    def test_non_string_input_is_rejected(self):
        with self.assertRaises(TypeError):
            count_tokens(None)


class CliTests(unittest.TestCase):
    def test_json_output(self):
        with tempfile.TemporaryDirectory() as directory:
            original = Path(directory) / "original.txt"
            original.write_text("one two three four", encoding="utf-8")
            process = subprocess.run(
                [sys.executable, "-m", "tokescore", "--original-file", str(original),
                 "--candidate", "one two", "--json"],
                cwd=ROOT, env={"PYTHONPATH": str(ROOT / "src")},
                text=True, capture_output=True, check=False,
            )
        self.assertEqual(process.returncode, 0, process.stderr)
        data = json.loads(process.stdout)
        self.assertEqual(data["score"], 25)
        self.assertEqual(data["tokens_saved"], 2)

    def test_usage_error_is_nonzero(self):
        self.assertEqual(main([]), 2)


if __name__ == "__main__":
    unittest.main()
