import unittest

from errors import PlanError
from plan.models import (
    MAX_SHOT_SECONDS,
    MIN_SHOT_SECONDS,
    Beat,
    Phrase,
    Transcript,
    Word,
    ZoneRule,
    default_zones,
)
from plan.timeline import from_beats, plan_timeline


def transcript(
    duration: float = 120.0,
    word: float = 0.3,
    gap: float = 0.1,
    pause_every: int = 15,
    pause: float = 0.5,
) -> Transcript:
    words: list[Word] = []
    moment = 0.0
    index = 0
    while moment + word < duration:
        suffix = "." if index % 8 == 0 else ""
        words.append(Word(moment, moment + word, f"palabra{index}{suffix}"))
        moment += word + (pause if index % pause_every == 0 else gap)
        index += 1
    return Transcript(language="es", duration=duration, words=words, text=" ".join(w.text for w in words))


class TimelineTest(unittest.TestCase):
    fps = 60.0

    def setUp(self) -> None:
        self.zones = default_zones()

    def _zone_for(self, moment: float) -> ZoneRule:
        for zone in self.zones:
            if zone.contains(moment):
                return zone
        return self.zones[-1]

    def test_all_non_tail_slots_use_exact_values(self) -> None:
        slots = plan_timeline(transcript(120), self.zones, self.fps)
        for slot in slots:
            if slot.tail:
                continue
            allowed = {round(value * self.fps) for value in self._zone_for(slot.start).values()}
            self.assertIn(slot.frames, allowed, slot.id)

    def test_zones_do_not_cross(self) -> None:
        slots = plan_timeline(transcript(120), self.zones, self.fps)
        for slot in slots:
            zone = self._zone_for(slot.start)
            if zone.end is not None:
                self.assertLessEqual(slot.end, zone.end + 1e-6, slot.id)

    def test_boundaries_land_on_30_and_120(self) -> None:
        slots = plan_timeline(transcript(150), self.zones, self.fps)
        ends = {round(slot.end, 3) for slot in slots}
        self.assertIn(30.0, ends)
        self.assertIn(120.0, ends)

    def test_covers_audio_exactly(self) -> None:
        data = transcript(120)
        slots = plan_timeline(data, self.zones, self.fps)

        self.assertEqual(slots[0].start, 0.0)
        self.assertAlmostEqual(slots[-1].end, data.duration, places=3)
        self.assertEqual(sum(slot.frames for slot in slots), round(data.duration * self.fps))
        for previous, following in zip(slots, slots[1:]):
            self.assertAlmostEqual(previous.end, following.start, places=6)

    def test_frames_match_durations(self) -> None:
        for slot in plan_timeline(transcript(90), self.zones, self.fps):
            self.assertAlmostEqual(slot.duration, slot.frames / self.fps, places=6)

    def test_integer_audio_has_no_tail(self) -> None:
        slots = plan_timeline(transcript(120), self.zones, self.fps)
        self.assertFalse(any(slot.tail for slot in slots))

    def test_tail_absorbs_remainder(self) -> None:
        data = transcript(79.667)
        slots = plan_timeline(data, self.zones, self.fps)

        tails = [slot for slot in slots if slot.tail]
        self.assertEqual(len(tails), 1)
        self.assertIs(slots[-1], tails[0])
        self.assertGreaterEqual(slots[-1].frames, round(0.5 * self.fps))
        self.assertEqual(sum(slot.frames for slot in slots), round(data.duration * self.fps))

    def test_pace_changes_the_rhythm(self) -> None:
        data = transcript(60, word=0.4, gap=0.6, pause_every=999)
        zone = [ZoneRule(0.0, None, 2.0, 5.0, (2.0, 3.0, 5.0))]
        fast = [Phrase("p001", 0.0, 60.0, "rápido", "fast")]
        slow = [Phrase("p001", 0.0, 60.0, "lento", "slow")]

        fast_slots = plan_timeline(data, zone, self.fps, phrases=fast)
        slow_slots = plan_timeline(data, zone, self.fps, phrases=slow)

        fast_mean = sum(slot.duration for slot in fast_slots) / len(fast_slots)
        slow_mean = sum(slot.duration for slot in slow_slots) / len(slow_slots)
        self.assertGreater(slow_mean, fast_mean)

    def test_unreachable_zone_falls_back(self) -> None:
        zones = [ZoneRule(0.0, 30.0, 4.0, 4.0, (4.0,)), ZoneRule(30.0, None, 2.0, 3.0, (2.0, 3.0))]
        slots = plan_timeline(transcript(45), zones, self.fps)
        self.assertEqual(sum(slot.frames for slot in slots), round(45 * self.fps))

    def test_short_audio_single_tail(self) -> None:
        slots = plan_timeline(transcript(1.5), self.zones, self.fps)
        self.assertEqual(len(slots), 1)
        self.assertTrue(slots[0].tail)
        self.assertAlmostEqual(slots[0].end, 1.5, places=3)


def words_transcript(duration: float = 12.0, word: float = 0.4, gap: float = 0.1) -> Transcript:
    words: list[Word] = []
    moment = 0.0
    index = 0
    while moment + word < duration:
        words.append(Word(moment, moment + word, f"palabra{index}"))
        moment += word + gap
        index += 1
    return Transcript("es", duration, words, " ".join(item.text for item in words), cache_key="k")


class FromBeatsTest(unittest.TestCase):
    fps = 60.0
    zones = default_zones()

    def test_covers_the_audio_exactly(self) -> None:
        data = words_transcript(12.0)
        beats = [Beat(0, 5), Beat(6, 13), Beat(14, len(data.words) - 1)]

        slots = from_beats(data, beats, self.zones, self.fps)

        self.assertEqual(slots[0].start, 0.0)
        self.assertAlmostEqual(slots[-1].end, data.duration, places=6)
        self.assertEqual(sum(slot.frames for slot in slots), round(data.duration * self.fps))
        for previous, following in zip(slots, slots[1:]):
            self.assertAlmostEqual(previous.end, following.start, places=6)

    def test_keeps_kind_and_effect(self) -> None:
        data = words_transcript(8.0)
        beats = [
            Beat(0, 4, "hook", "zoom_in"),
            Beat(5, len(data.words) - 1, "list", "none"),
        ]

        slots = from_beats(data, beats, self.zones, self.fps)

        self.assertEqual(slots[0].kind, "hook")
        self.assertEqual(slots[0].effect, "zoom_in")
        self.assertEqual(slots[1].kind, "list")
        self.assertEqual(slots[1].effect, "none")

    def test_merges_a_shot_below_the_hard_minimum(self) -> None:
        data = words_transcript(8.0)
        beats = [Beat(0, 5), Beat(6, 6), Beat(7, len(data.words) - 1)]

        slots = from_beats(data, beats, self.zones, self.fps)

        self.assertTrue(all(slot.duration >= MIN_SHOT_SECONDS - 0.01 for slot in slots))

    def test_splits_a_shot_above_the_hard_maximum(self) -> None:
        data = words_transcript(30.0, word=0.4, gap=0.1)
        beats = [Beat(0, len(data.words) - 1)]

        slots = from_beats(data, beats, self.zones, self.fps)

        self.assertGreater(len(slots), 1)
        self.assertTrue(all(slot.duration <= MAX_SHOT_SECONDS + 0.01 for slot in slots))

    def test_only_the_last_slot_is_marked_as_tail(self) -> None:
        data = words_transcript(10.0)
        beats = [Beat(0, 8), Beat(9, len(data.words) - 1)]

        slots = from_beats(data, beats, self.zones, self.fps)

        self.assertEqual([slot.tail for slot in slots], [False, True])

    def test_without_beats_raises(self) -> None:
        with self.assertRaises(PlanError):
            from_beats(words_transcript(4.0), [], self.zones, self.fps)

    def test_beats_must_cover_every_word(self) -> None:
        data = words_transcript(8.0)
        last = len(data.words) - 1

        with self.assertRaises(PlanError):
            from_beats(data, [Beat(0, 2), Beat(4, last)], self.zones, self.fps)
        with self.assertRaises(PlanError):
            from_beats(data, [Beat(0, last - 1)], self.zones, self.fps)

    def test_backwards_word_times_are_rejected(self) -> None:
        data = words_transcript(8.0)
        last = len(data.words) - 1
        data.words[5] = Word(data.words[1].start, data.words[1].end, "back")

        with self.assertRaises(PlanError) as context:
            from_beats(data, [Beat(0, last)], self.zones, self.fps)
        self.assertIn("retroceden", str(context.exception))

    def test_word_outside_the_audio_is_rejected(self) -> None:
        data = words_transcript(8.0)
        last = len(data.words) - 1
        data.words[last].end = data.duration + 1.0

        with self.assertRaises(PlanError) as context:
            from_beats(data, [Beat(0, last)], self.zones, self.fps)
        self.assertIn("fuera del audio", str(context.exception))


if __name__ == "__main__":
    unittest.main()
