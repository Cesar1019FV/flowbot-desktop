import tempfile
import unittest
from pathlib import Path

from plan import rhythm
from plan.models import Phrase, Project, Transcript, Word, ZoneRule


def sample_transcript() -> Transcript:
    words = [
        Word(0.0, 0.3, "Hola,"),
        Word(0.4, 0.7, "esto"),
        Word(0.8, 1.1, "es"),
        Word(1.2, 1.5, "una"),
        Word(1.6, 1.9, "prueba."),
        Word(2.6, 2.9, "Segunda"),
        Word(3.0, 3.3, "frase."),
    ]
    return Transcript("es", 3.5, words, "Hola, esto es una prueba. Segunda frase.", cache_key="k")


class BuildPhrasesTest(unittest.TestCase):
    def test_splits_by_punctuation_and_pauses(self) -> None:
        phrases = rhythm.build_phrases(sample_transcript())
        self.assertEqual(len(phrases), 2)
        self.assertEqual(phrases[0].text, "Hola, esto es una prueba.")
        self.assertEqual(phrases[1].text, "Segunda frase.")
        self.assertAlmostEqual(phrases[1].start, 2.6, places=3)


class HeuristicTest(unittest.TestCase):
    def test_paces(self) -> None:
        fast = Phrase("p1", 0, 1.2, "uno dos tres")
        normal = Phrase("p2", 0, 4.0, " ".join(["palabra"] * 10))
        slow = Phrase("p3", 0, 7.0, " ".join(["palabra"] * 18))
        self.assertEqual(rhythm.heuristic_pace(fast), "fast")
        self.assertEqual(rhythm.heuristic_pace(normal), "normal")
        self.assertEqual(rhythm.heuristic_pace(slow), "slow")

    def test_preferred_seconds_by_zone(self) -> None:
        zone = ZoneRule(0, None, 2, 5, (2, 3, 5))
        self.assertEqual(rhythm.preferred_seconds("fast", zone), 2.0)
        self.assertEqual(rhythm.preferred_seconds("normal", zone), 3.0)
        self.assertEqual(rhythm.preferred_seconds("slow", zone), 5.0)


class EnsureTest(unittest.TestCase):
    def _project(self, tmp: str) -> Project:
        return Project(work_dir=Path(tmp), input_path=Path(tmp) / "a.mp3")

    def test_uses_the_heuristic_and_stores_the_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp)

            phrases = rhythm.ensure(project, sample_transcript())

            self.assertEqual(len(phrases), 2)
            self.assertTrue(all(phrase.pace in rhythm.PACES for phrase in phrases))
            self.assertEqual(project.phrases, phrases)
            self.assertEqual(project.rhythm_key, "k|heuristic-v2")

    def test_reuses_the_phrases_when_the_key_matches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp)
            transcript = sample_transcript()
            rhythm.ensure(project, transcript)
            project.phrases[0].pace = "slow"

            again = rhythm.ensure(project, transcript)

            self.assertIs(again, project.phrases)
            self.assertEqual(again[0].pace, "slow")

    def test_empty_transcript_returns_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = self._project(tmp)
            empty = Transcript("es", 0.0, [], "", cache_key="e")
            self.assertEqual(rhythm.ensure(project, empty), [])


if __name__ == "__main__":
    unittest.main()
