import unittest
from pathlib import Path

import config
from media.stills import (
    Still,
    exact_filter,
    render_args,
    still_inputs,
    zoom_amount,
)


class ZoomAmountTest(unittest.TestCase):
    def test_amount_grows_with_the_seconds_of_the_shot(self) -> None:
        short = Still(Path("a.png"), frames=60, effect="zoom_in")
        medium = Still(Path("a.png"), frames=120, effect="zoom_in")

        self.assertEqual(zoom_amount(short, 60.0), config.ZOOM_MIN)
        self.assertAlmostEqual(zoom_amount(medium, 60.0), 2.0 * config.ZOOM_RATE)
        self.assertLess(zoom_amount(short, 60.0), zoom_amount(medium, 60.0))

    def test_long_shots_are_capped(self) -> None:
        still = Still(Path("a.png"), frames=600, effect="zoom_out")
        self.assertEqual(zoom_amount(still, 60.0), config.ZOOM_MAX)

    def test_very_short_or_static_shots_do_not_move(self) -> None:
        self.assertEqual(
            zoom_amount(Still(Path("a.png"), frames=30, effect="zoom_in"), 60.0),
            0.0,
        )
        self.assertEqual(
            zoom_amount(Still(Path("a.png"), frames=300, effect="none"), 60.0),
            0.0,
        )
        self.assertEqual(
            zoom_amount(Still(Path("a.png"), frames=300, effect="inventado"), 60.0),
            0.0,
        )


class ExactRenderTest(unittest.TestCase):
    def test_filter_trims_each_image_to_its_exact_frames_and_concats(self) -> None:
        stills = [Still(Path("a.png"), 180), Still(Path("b.png"), 120)]

        graph = exact_filter(stills, (1920, 1080))

        self.assertIn("[0:v]scale=1920:1080", graph)
        self.assertIn("trim=end_frame=180", graph)
        self.assertIn("[1:v]scale=1920:1080", graph)
        self.assertIn("trim=end_frame=120", graph)
        self.assertIn("setpts=PTS-STARTPTS[v0]", graph)
        self.assertIn("setpts=PTS-STARTPTS[v1]", graph)
        self.assertIn("[v0][v1]concat=n=2:v=1:a=0,format=yuv420p[v]", graph)
        self.assertNotIn("duration ", graph)
        self.assertNotIn("perspective", graph)

    def test_zoom_in_uses_perspective_centered(self) -> None:
        still = Still(Path("a.png"), frames=120, effect="zoom_in")

        graph = exact_filter([still], (1920, 1080), fps=60.0)

        self.assertIn("perspective=", graph)
        self.assertIn("W/2-W/(2*(1+0.0700*in/119))", graph)
        self.assertIn("interpolation=cubic", graph)
        self.assertIn("eval=frame", graph)
        self.assertIn("trim=end_frame=120", graph)

    def test_zoom_out_starts_zoomed_and_ends_at_full_frame(self) -> None:
        still = Still(Path("a.png"), frames=120, effect="zoom_out")

        graph = exact_filter([still], (1080, 1920), fps=60.0)

        self.assertIn("1.0700-0.0700*in/119", graph)
        self.assertNotIn("zoompan", graph)

    def test_subtitles_and_zoom_share_the_same_pass(self) -> None:
        still = Still(Path("a.png"), frames=60, effect="zoom_in")

        graph = exact_filter([still], (1920, 1080), overlay=1, fps=60.0)

        self.assertIn("perspective=", graph)
        self.assertIn("[1:v]fps=60", graph)
        self.assertIn("overlay=0:0", graph)

    def test_filter_with_one_image_does_not_concat(self) -> None:
        graph = exact_filter([Still(Path("a.png"), 30)], (1080, 1920))

        self.assertIn("[0:v]scale=1080:1920", graph)
        self.assertIn("trim=end_frame=30", graph)
        self.assertIn("[v0]format=yuv420p[v]", graph)
        self.assertNotIn("concat=", graph)

    def test_inputs_loop_each_image_with_one_extra_frame_of_margin(self) -> None:
        args = still_inputs([Still(Path("a.png"), 180)], 60.0)
        joined = " ".join(args)

        self.assertIn("-loop 1 -framerate 60 -t 3.016667 -i a.png", joined)

    def test_render_args_add_audio_and_exact_frames(self) -> None:
        stills = [Still(Path("a.png"), 180), Still(Path("b.png"), 120)]
        args = render_args(
            stills,
            Path("audio.wav"),
            Path("out.mp4"),
            60.0,
            5.0,
            300,
            Path("filters.txt"),
        )
        joined = " ".join(args)

        self.assertNotIn("-f concat", joined)
        self.assertIn("-filter_complex_script filters.txt", joined)
        self.assertIn("-map [v] -map 2:a:0", joined)
        self.assertIn("-tune stillimage", joined)
        self.assertIn("-frames:v 300", joined)
        self.assertIn("-t 5.000000", joined)
        self.assertIn("-shortest", joined)
        self.assertIn("-movflags +faststart", joined)
        self.assertIn("-c:v libx264", joined)
        self.assertIn("-preset veryfast", joined)
        self.assertIn("-crf 20", joined)
        self.assertIn("-c:a aac", joined)


if __name__ == "__main__":
    unittest.main()
