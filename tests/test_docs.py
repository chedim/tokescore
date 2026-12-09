"""The front door says what tokescore is: an AI seat scorer.

Written before the README rewrite. tokescore is not a text comparator that
weighs two strings; it scores a *seat* -- a persistent agent answering per
turn with graph-backed memory -- on delivered quality against spent
tokens. The token score is a component, not the product.
"""

import pathlib
import unittest

README = pathlib.Path(__file__).resolve().parents[1] / "README.md"


def readme() -> str:
    return README.read_text(encoding="utf-8")


def opening_paragraphs(text: str, n: int = 3) -> str:
    blocks = [b.strip() for b in text.split("\n\n") if b.strip()]
    return "\n\n".join(blocks[:n]).casefold()


class ReadmeFramingTests(unittest.TestCase):
    def test_opening_frames_the_subject_as_an_ai_seat(self):
        opening = opening_paragraphs(readme())
        self.assertIn("seat", opening, "the README must name the thing it scores")
        self.assertIn("memor", opening, "a seat is defined by its memory")

    def test_opening_scores_quality_against_spent_tokens(self):
        opening = opening_paragraphs(readme())
        self.assertIn("token", opening)
        self.assertTrue(
            "quality" in opening or "answer" in opening,
            "resources are only half the score; delivered answers are the other",
        )

    def test_readme_does_not_present_tokescore_as_a_text_comparator(self):
        opening = opening_paragraphs(readme())
        self.assertNotIn("comparing an original text", opening)
        self.assertNotIn("compression heuristic", opening)

    def test_the_text_scorer_is_kept_as_a_documented_component(self):
        text = readme().casefold()
        self.assertIn("lexical_recall", text)
        self.assertIn("compression_ratio", text)


if __name__ == "__main__":
    unittest.main()
