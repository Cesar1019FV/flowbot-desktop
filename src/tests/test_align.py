import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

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
            self.assertEqual(align.cache_suffix(), "whisperx-v1")
        with mock.patch.object(align, "available", return_value=False):
            self.assertEqual(align.cache_suffix(), "words")


if __name__ == "__main__":
    unittest.main()
