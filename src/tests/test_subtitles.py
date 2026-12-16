"""Pruebas de los subtítulos: reparto, pintado y concat."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import config
from media.stills import Still, exact_filter, render_args
from media.subs_layout import Layout, SubState, resolve
from media.subs_render import overlay_list, write_srt
from plan.models import Project, SubtitleStyle, Word


def _words(count: int = 9, step: float = 0.5) -> list[Word]:
    return [Word(start=index * step, end=index * step + step * 0.8, text=f"w{index}")
            for index in range(count)]


class ResolveTest(unittest.TestCase):
    def test_preset_fills_what_the_user_left_empty(self) -> None:
        style = resolve(SubtitleStyle(preset="tiktok"), 1920, 1080)

        self.assertEqual(style.font_size, int(1080 * 0.05))
        self.assertEqual(style.position, "lower")
        self.assertEqual(style.highlight_color, "#FFD700")
        self.assertEqual(style.margin_x, int(1920 * 0.08))

    def test_explicit_values_win_over_the_preset(self) -> None:
        style = resolve(
            SubtitleStyle(
                preset="tiktok",
                font_size=90,
                highlight_color="#FF0000",
                position="center",
                max_lines=2,
            ),
            1080,
            1920,
        )

        self.assertEqual(style.font_size, 90)
        self.assertEqual(style.highlight_color, "#FF0000")
        self.assertEqual(style.position, "center")
        self.assertEqual(style.max_lines, 2)

    def test_zero_margin_is_respected(self) -> None:
        style = resolve(SubtitleStyle(margin_x=0), 1920, 1080)

        self.assertEqual(style.margin_x, 0)

    def test_highlight_below_base_size_is_disabled(self) -> None:
        style = resolve(SubtitleStyle(font_size=100, highlight_size=80), 1920, 1080)

        self.assertEqual(style.highlight_size, 0)


class LayoutTest(unittest.TestCase):
    def _layout(self, **changes) -> Layout:
        style = SubtitleStyle(font_size=40, **changes)
        return Layout((640, 360), resolve(style, 640, 360))

    def test_karaoke_builds_one_state_per_word(self) -> None:
        states = self._layout(mode="karaoke").states(_words(9), 10.0)

        self.assertEqual(len(states), 9)
        self.assertEqual(len(states[0].words), 1)
        self.assertTrue(states[0].words[0].current)
        self.assertTrue(any(word.current for word in states[-1].words))

    def test_word_mode_shows_a_single_word(self) -> None:
        states = self._layout(mode="word").states(_words(4), 10.0)

        self.assertEqual(len(states), 4)
        self.assertTrue(all(len(state.words) == 1 for state in states))

    def test_chunk_mode_keeps_the_block_and_moves_the_highlight(self) -> None:
        states = self._layout(mode="chunk", words_per_chunk=3).states(_words(6), 10.0)

        self.assertEqual(len(states), 6)
        self.assertEqual(len(states[0].words), 3)
        self.assertTrue(states[0].words[0].current)
        self.assertTrue(states[1].words[1].current)

    def test_states_never_overlap_and_fit_the_video(self) -> None:
        states = self._layout(mode="karaoke").states(_words(20), 5.0)

        for state in states:
            self.assertGreaterEqual(state.start, 0.0)
            self.assertLessEqual(state.end, 5.0)
            self.assertLess(state.start, state.end)
        for before, after in zip(states, states[1:]):
            self.assertLessEqual(before.end, after.start)

    def test_uppercase_is_applied_to_the_text(self) -> None:
        states = self._layout(mode="word", uppercase=True).states(_words(1), 2.0)

        self.assertEqual(states[0].words[0].text, "W0")

    def test_empty_transcript_yields_no_states(self) -> None:
        self.assertEqual(self._layout().states([], 10.0), [])


class OverlayTest(unittest.TestCase):
    def test_concat_durations_cover_the_video_exactly(self) -> None:
        layout = Layout((640, 360), resolve(SubtitleStyle(font_size=40), 640, 360))
        states = layout.states(_words(6), 4.0)
        pngs = [Path(f"sub_{index}.png") for index in range(len(states))]

        with tempfile.TemporaryDirectory() as temp:
            path = overlay_list(
                Path(temp) / "subs.txt", states, pngs, 4.0, Path(temp) / "blank.png"
            )
            lines = path.read_text(encoding="utf-8").splitlines()

        durations = [float(line.split()[1]) for line in lines if line.startswith("duration ")]
        self.assertAlmostEqual(sum(durations), 4.0)
        self.assertTrue(lines[-1].startswith("file "))

    def test_short_gaps_are_glued_so_text_does_not_flicker(self) -> None:
        states = [
            SubState(words=[], start=0.0, end=0.9),
            SubState(words=[], start=1.0, end=2.0),
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = overlay_list(
                Path(temp) / "subs.txt",
                states,
                [Path("a.png"), Path("b.png")],
                2.0,
                Path(temp) / "blank.png",
            )
            lines = path.read_text(encoding="utf-8").splitlines()

        files = [line for line in lines if line.startswith("file ")]
        self.assertEqual(len(files), 3)  # a, b y el cierre sin duración
        durations = [float(line.split()[1]) for line in lines if line.startswith("duration ")]
        self.assertAlmostEqual(durations[0], 1.0)
        self.assertAlmostEqual(sum(durations), 2.0)

    def test_real_silence_still_gets_a_transparent_frame(self) -> None:
        states = [
            SubState(words=[], start=0.0, end=0.9),
            SubState(words=[], start=1.4, end=2.0),
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = overlay_list(
                Path(temp) / "subs.txt",
                states,
                [Path("a.png"), Path("b.png")],
                2.0,
                Path(temp) / "blank.png",
            )
            lines = path.read_text(encoding="utf-8").splitlines()

        durations = [float(line.split()[1]) for line in lines if line.startswith("duration ")]
        self.assertIn(0.5, durations)

    def test_srt_groups_words_in_blocks(self) -> None:
        words = [
            Word(start=0.0, end=1.5, text="hola"),
            Word(start=1.6, end=2.25, text="mundo"),
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = write_srt(words, Path(temp) / "video.srt")
            text = path.read_text(encoding="utf-8")

        self.assertIn("00:00:00,000 --> 00:00:02,250", text)
        self.assertIn("hola mundo", text)
        self.assertTrue(text.startswith("1"))

    def test_srt_numbers_each_block_in_sequence(self) -> None:
        words = [
            Word(start=index * 0.5, end=index * 0.5 + 0.4, text=f"w{index}")
            for index in range(config.SRT_WORDS_PER_BLOCK * 2)
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = write_srt(words, Path(temp) / "video.srt")
            lines = path.read_text(encoding="utf-8").splitlines()

        numbers = [line for line in lines if line.strip().isdigit()]
        self.assertEqual(numbers, ["1", "2"])


class RenderArgsTest(unittest.TestCase):
    def test_filter_burns_the_overlay_input(self) -> None:
        stills = [Still(Path("a.png"), 60)]

        graph = exact_filter(stills, (1080, 1920), overlay=1, fps=60.0)

        self.assertIn("[1:v]fps=60", graph)
        self.assertIn("format=yuva420p", graph)
        self.assertIn("[vbase][sub]overlay=0:0", graph)
        self.assertIn("format=yuv420p[v]", graph)

    def test_render_args_place_the_concat_before_the_audio(self) -> None:
        args = render_args(
            [Still(Path("a.png"), 60), Still(Path("b.png"), 60)],
            Path("audio.wav"),
            Path("out.mp4"),
            60.0,
            2.0,
            120,
            Path("filters.txt"),
            overlay=Path("subs.txt"),
        )
        joined = " ".join(args)

        self.assertIn("-f concat -safe 0 -i subs.txt -i audio.wav", joined)
        self.assertIn("-map 3:a:0", joined)

    def test_render_without_overlay_keeps_the_audio_index(self) -> None:
        args = render_args(
            [Still(Path("a.png"), 60)],
            Path("audio.wav"),
            Path("out.mp4"),
            60.0,
            1.0,
            60,
            Path("filters.txt"),
        )

        self.assertIn("-map 1:a:0", " ".join(args))


class ModelTest(unittest.TestCase):
    def test_style_round_trips_through_json(self) -> None:
        style = SubtitleStyle(
            enabled=True,
            mode="chunk",
            preset="shorts",
            font_size=None,
            outline_width=0,
            highlight_size=120,
            export_srt=True,
        )

        again = SubtitleStyle.from_dict(style.to_dict())

        self.assertEqual(again, style)

    def test_old_project_loads_with_subtitles_off(self) -> None:
        data = {"work_dir": ".", "input_path": "input.mp3"}

        project = Project.from_dict(data)

        self.assertFalse(project.subtitles.enabled)
        self.assertEqual(project.subtitles.preset, "tiktok")

    def test_project_saves_the_subtitle_style(self) -> None:
        project = Project.from_dict({"work_dir": ".", "input_path": "input.mp3"})
        project.subtitles = SubtitleStyle(enabled=True, mode="word")

        self.assertTrue(project.to_dict()["subtitles"]["enabled"])

    def test_bundled_font_exists(self) -> None:
        self.assertTrue(Path(config.SUBTITLE_FONT).is_file())


if __name__ == "__main__":
    unittest.main()
