import json
import unittest
from pathlib import Path

from errors import LLMError, StopRequested
from plan import beats
from plan.models import Beat, Project, Transcript, Word, ZoneRule, default_zones


def transcript(count: int = 60, duration: float = 24.0) -> Transcript:
    words = [
        Word(index * 0.4, index * 0.4 + 0.3, f"palabra{index}")
        for index in range(count)
    ]
    return Transcript("es", duration, words, " ".join(word.text for word in words), cache_key="k")


def project() -> Project:
    return Project(work_dir=Path("."), input_path=Path("a.mp3"), zones=default_zones())


class GroupingLLM:
    """Divide cada ventana en grupos de cuatro palabras."""

    name = "openai"

    def __init__(self, size: int = 4) -> None:
        self.size = size
        self.payloads: list[dict] = []

    def json(self, system: str, user: str):
        payload = json.loads(user)
        self.payloads.append(payload)
        words = payload["words"]
        result = []
        for index in range(0, len(words), self.size):
            chunk = words[index : index + self.size]
            result.append(
                {
                    "from": chunk[0]["i"],
                    "to": chunk[-1]["i"],
                    "kind": "scene",
                    "effect": "none",
                }
            )
        return {"beats": result}

    def text(self, system: str, user: str) -> str:
        return ""


class ExplodingLLM:
    name = "openai"

    def json(self, system: str, user: str):
        raise LLMError("sin respuesta")

    def text(self, system: str, user: str) -> str:
        return ""


class PromptTest(unittest.TestCase):
    def test_prompt_keeps_the_three_windows_and_the_contract(self) -> None:
        prompt = beats.BEATS_SYSTEM

        self.assertIn("0–30 s: 1–3 s", prompt)
        self.assertIn("30–120 s: 1–5 s", prompt)
        self.assertIn("120 s en adelante: 3–5 s", prompt)
        self.assertIn("Enumeraciones", prompt)
        self.assertIn("Abraham, Isaac y Jacob", prompt)
        self.assertIn('"beats"', prompt)
        self.assertIn("sin huecos, sin solapes", prompt)

    def test_kinds_cover_the_prompt_list(self) -> None:
        for kind in ("hook", "list", "number", "question", "answer", "close"):
            self.assertIn(kind, beats.KINDS)

    def test_prompt_asks_for_dispersed_camera_effects(self) -> None:
        prompt = beats.BEATS_SYSTEM

        self.assertIn("zoom_in", prompt)
        self.assertIn("zoom_out", prompt)
        self.assertIn('"effect"', prompt)
        self.assertNotIn('"why"', prompt)


class ProposeTest(unittest.TestCase):
    def test_one_call_per_window_and_full_coverage(self) -> None:
        llm = GroupingLLM()

        result = beats.propose(project(), transcript(), llm)

        self.assertEqual(len(llm.payloads), 1)
        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[-1].last, 59)
        for previous, following in zip(result, result[1:]):
            self.assertEqual(previous.last + 1, following.first)

    def test_long_audio_splits_into_windows(self) -> None:
        data = transcript(count=400, duration=160.0)
        llm = GroupingLLM()

        result = beats.propose(project(), data, llm)

        self.assertGreaterEqual(len(llm.payloads), 2)
        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[-1].last, 399)

    def test_payload_carries_clock_targets_and_window(self) -> None:
        llm = GroupingLLM()

        beats.propose(project(), transcript(), llm)

        payload = llm.payloads[0]
        self.assertIn("targets", payload)
        self.assertEqual(payload["window"]["first"], 1)
        self.assertIn("s", payload["words"][0])
        self.assertIn("w", payload["words"][0])

    def test_falls_back_window_by_window_when_the_llm_fails(self) -> None:
        logs: list[str] = []

        result = beats.propose(project(), transcript(), ExplodingLLM(), logs.append)

        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[-1].last, 59)
        self.assertTrue(any("la IA falló" in message for message in logs))

    def test_stop_is_respected(self) -> None:
        with self.assertRaises(StopRequested):
            beats.propose(project(), transcript(), GroupingLLM(), stop=lambda: True)

    def test_reports_progress_up_to_100(self) -> None:
        seen: list[float] = []

        beats.propose(project(), transcript(), GroupingLLM(), on_progress=seen.append)

        self.assertEqual(seen[0], 0.0)
        self.assertEqual(seen[-1], 100.0)

    def test_empty_transcript_raises(self) -> None:
        empty = Transcript("es", 0.0, [], "", cache_key="e")
        with self.assertRaises(LLMError):
            beats.propose(project(), empty, GroupingLLM())

    def test_short_shots_and_long_runs_lose_the_zoom(self) -> None:
        data = transcript(count=20, duration=8.0)
        cuts = [
            Beat(0, 4, "detail", "zoom_in"),
            Beat(5, 9, "detail", "zoom_in"),
            Beat(10, 14, "detail", "zoom_in"),
            Beat(15, 19, "close", "zoom_in"),
        ]

        result = beats._disperse(cuts, data.words)

        self.assertEqual(
            [beat.effect for beat in result],
            ["zoom_in", "zoom_in", "none", "zoom_in"],
        )

        short = beats._disperse([Beat(0, 1, "detail", "zoom_out")], data.words)
        self.assertEqual(short[0].effect, "none")


class ParseTest(unittest.TestCase):
    def test_accepts_numbers_and_word_ids(self) -> None:
        window = beats.Window(0, 9)

        result = beats.parse(
            {"beats": [{"from": 1, "to": 3}, {"from": "w005", "to": "w006"}]},
            window,
        )

        self.assertEqual([(beat.first, beat.last) for beat in result], [(0, 2), (4, 5)])

    def test_clamps_to_the_window_and_drops_overlaps(self) -> None:
        window = beats.Window(10, 19)

        result = beats.parse(
            {"beats": [{"from": 1, "to": 4}, {"from": 12, "to": 15}, {"from": 14, "to": 17}]},
            window,
        )

        self.assertEqual(
            [(beat.first, beat.last) for beat in result], [(11, 14), (15, 16)]
        )

    def test_unknown_kind_becomes_scene(self) -> None:
        result = beats.parse(
            {"beats": [{"from": 1, "to": 2, "kind": "inventado"}]}, beats.Window(0, 9)
        )
        self.assertEqual(result[0].kind, "scene")

    def test_effect_accepts_aliases_and_defaults_to_none(self) -> None:
        result = beats.parse(
            {
                "beats": [
                    {"from": 1, "to": 2, "effect": "Zoom In"},
                    {"from": 3, "to": 4, "effect": "alejar"},
                    {"from": 5, "to": 6, "effect": "inventado"},
                ]
            },
            beats.Window(0, 9),
        )

        self.assertEqual(
            [beat.effect for beat in result], ["zoom_in", "zoom_out", "none"]
        )

    def test_garbage_is_ignored(self) -> None:
        self.assertEqual(beats.parse({"beats": ["x", {}, {"from": None}]}, beats.Window(0, 9)), [])
        self.assertEqual(beats.parse("nada", beats.Window(0, 9)), [])


class ViolationsTest(unittest.TestCase):
    def test_hook_zone_has_no_long_exception(self) -> None:
        data = transcript(count=15, duration=6.0)
        beat = Beat(0, 14, "close", "")

        self.assertGreater(beats._violations([beat], data.words, default_zones()), 0)

    def test_long_close_is_allowed_later(self) -> None:
        data = transcript(count=15, duration=6.0)
        shifted = [Word(word.start + 40, word.end + 40, word.text) for word in data.words]
        beat = Beat(0, 14, "close", "")

        self.assertEqual(beats._violations([beat], shifted, default_zones()), 0)


class NormaliseTest(unittest.TestCase):
    def test_fills_gaps_and_extends_the_tail(self) -> None:
        result = beats.normalise([Beat(0, 2), Beat(6, 8)], 10)

        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[0].last, 5)
        self.assertEqual(result[-1].last, 9)

    def test_removes_overlaps(self) -> None:
        result = beats.normalise([Beat(0, 4), Beat(3, 6)], 8)

        self.assertEqual([(beat.first, beat.last) for beat in result], [(0, 4), (5, 7)])

    def test_creates_a_filler_when_nothing_covers_the_start(self) -> None:
        result = beats.normalise([Beat(4, 7)], 8)

        self.assertEqual(result[0].first, 0)
        self.assertEqual(result[0].last, 3)
        self.assertEqual(result[1].first, 4)

    def test_absorbs_the_tail_into_the_last_beat(self) -> None:
        result = beats.normalise([Beat(0, 1)], 5)

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].last, 4)


if __name__ == "__main__":
    unittest.main()
