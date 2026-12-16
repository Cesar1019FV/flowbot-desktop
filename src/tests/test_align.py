import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from plan.models import Word
from speech import align


class MergeTimingsTest(unittest.TestCase):
    def test_uses_aligned_times_and_keeps_punctuation(self) -> None:
        original = [
            {"start": 0.0, "end": 1.0, "text": "Hello,"},
            {"start": 1.0, "end": 2.0, "text": "world."},
        ]
        aligned = [
            {"word": "Hello", "start": 0.1, "end": 0.9},
            {"word": "world", "start": 1.1, "end": 1.8},
        ]

        merged = align.merge_timings(original, aligned)

        self.assertIsNotNone(merged)
        assert merged is not None
        self.assertEqual(merged[0]["text"], "Hello,")
        self.assertEqual(merged[0]["start"], 0.1)
        self.assertEqual(merged[1]["text"], "world.")
        self.assertEqual(merged[1]["end"], 1.8)

    def test_unaligned_word_keeps_its_original_time(self) -> None:
        original = [
            {"start": 0.0, "end": 1.0, "text": "Hello"},
            {"start": 1.0, "end": 2.0, "text": "2014"},
            {"start": 2.0, "end": 3.0, "text": "world"},
        ]
        aligned = [
            {"word": "Hello", "start": 0.2, "end": 0.9},
            {"word": "world", "start": 2.1, "end": 2.8},
        ]

        merged = align.merge_timings(original, aligned)

        self.assertIsNotNone(merged)
        assert merged is not None
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[1]["text"], "2014")
        self.assertEqual(merged[1]["start"], 1.0)
        self.assertEqual(merged[1]["end"], 2.0)
        self.assertEqual(merged[2]["start"], 2.1)

    def test_empty_input_returns_none(self) -> None:
        self.assertIsNone(align.merge_timings([], [{"word": "x", "start": 0, "end": 1}]))

    def test_unaligned_compound_does_not_jump_to_a_later_repeated_word(self) -> None:
        original = [
            {"start": 27.184, "end": 27.426, "text": "Those"},
            {"start": 27.600, "end": 27.750, "text": "autism"},
            {"start": 27.820, "end": 28.200, "text": "-linked"},
            {"start": 28.250, "end": 28.500, "text": "genes"},
        ]
        aligned = [
            {"word": "Those", "start": 27.200, "end": 27.430},
            {"word": "autism-linked", "start": 27.590, "end": 28.150},
            {"word": "genes", "start": 28.260, "end": 28.490},
            {"word": "autism", "start": 51.227, "end": 51.668},
        ]

        merged = align.merge_timings(original, aligned)

        self.assertIsNotNone(merged)
        assert merged is not None
        self.assertEqual([row["text"] for row in merged], [row["text"] for row in original])
        self.assertLess(max(row["start"] for row in merged), 30.0)
        self.assertEqual(merged[0]["start"], 27.200)
        self.assertEqual(merged[1]["start"], 27.600)
        self.assertEqual(merged[2]["start"], 27.820)
        self.assertAlmostEqual(merged[3]["start"], 28.26, delta=0.02)
        for previous, following in zip(merged, merged[1:]):
            self.assertGreaterEqual(following["start"], previous["start"])

    def test_a_far_duplicate_match_keeps_the_original_time(self) -> None:
        original = [
            {"start": 0.0, "end": 0.4, "text": "hello"},
            {"start": 0.5, "end": 0.9, "text": "world"},
            {"start": 1.0, "end": 1.4, "text": "hello"},
        ]
        aligned = [
            {"word": "hello", "start": 0.05, "end": 0.35},
            {"word": "hello", "start": 50.0, "end": 50.4},
        ]

        merged = align.merge_timings(original, aligned)

        self.assertIsNotNone(merged)
        assert merged is not None
        self.assertEqual(merged[0]["start"], 0.05)
        self.assertEqual(merged[2]["start"], 1.0)
        self.assertLess(merged[-1]["end"], 2.0)

    def test_validate_words_detects_backwards_and_out_of_range_times(self) -> None:
        backwards = [
            {"start": 0.0, "end": 0.5, "text": "a"},
            {"start": 2.0, "end": 2.5, "text": "b"},
            {"start": 1.0, "end": 1.5, "text": "c"},
        ]
        self.assertIn("retrocede", align.validate_words(backwards) or "")

        outside = [{"start": 179.0, "end": 181.0, "text": "late"}]
        self.assertIn("fuera del audio", align.validate_words(outside, 180.0) or "")
        valid = [{"start": 179.0, "end": 179.5, "text": "late"}]
        self.assertIsNone(align.validate_words(valid, 180.0))
        objects = [Word(0.0, 0.5, "hola"), Word(0.6, 1.0, "mundo")]
        self.assertIsNone(align.validate_words(objects, 2.0))
        self.assertIsNotNone(align.validate_words([Word(2.0, 1.0, "mal")], 2.0))


class AlignWordsTest(unittest.TestCase):
    def test_falls_back_when_whisperx_is_not_available(self) -> None:
        logs: list[str] = []
        with mock.patch.object(align, "available", return_value=False):
            result = align.align_words(
                [{"text": "Hello", "start": 0, "end": 1}],
                Path("audio.wav"),
                "en",
                "cpu",
                [{"start": 0, "end": 1, "text": "Hello"}],
                logs.append,
            )

        self.assertIsNone(result)
        self.assertTrue(any("WhisperX no está instalado" in message for message in logs))

    def test_uses_whisperx_align_result(self) -> None:
        fake = types.SimpleNamespace(
            load_audio=lambda _path: "audio",
            load_align_model=lambda **_kwargs: ("model", "metadata"),
            align=lambda *_args, **_kwargs: {
                "segments": [
                    {
                        "words": [
                            {"word": "Hello", "start": 0.1, "end": 0.8},
                            {"word": "world", "start": 0.9, "end": 1.7},
                        ]
                    }
                ]
            },
        )
        logs: list[str] = []
        with mock.patch.object(align, "available", return_value=True), mock.patch.dict(
            sys.modules, {"whisperx": fake}
        ):
            result = align.align_words(
                [{"text": "Hello world", "start": 0, "end": 2}],
                Path("audio.wav"),
                "en",
                "cpu",
                [
                    {"start": 0.0, "end": 0.9, "text": "Hello"},
                    {"start": 1.0, "end": 2.0, "text": "world"},
                ],
                logs.append,
            )

        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result[0]["start"], 0.1)
        self.assertEqual(result[1]["end"], 1.7)
        self.assertTrue(any("desplazamiento medio" in message for message in logs))

    def test_cache_suffix_marks_the_alignment_mode(self) -> None:
        with mock.patch.object(align, "available", return_value=True):
            self.assertEqual(align.cache_suffix(), "whisperx-v2")
        with mock.patch.object(align, "available", return_value=False):
            self.assertEqual(align.cache_suffix(), "words")


if __name__ == "__main__":
    unittest.main()
