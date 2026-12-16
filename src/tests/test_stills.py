import unittest
from pathlib import Path

from media.stills import (
    Still,
    exact_filter,
    render_args,
    segment_args,
    still_inputs,
)


class StillsArgsTest(unittest.TestCase):
    def test_segment_is_frame_exact(self) -> None:
        still = Still(Path("a.png"), frames=90)
        args = segment_args(still, Path("out.mp4"), 30.0, (1920, 1080))
        joined = " ".join(args)

        self.assertIn("-frames:v 90", joined)
        self.assertIn("scale=1920:1080", joined)
        self.assertIn("crop=1920:1080", joined)
        self.assertIn("setsar=1", joined)
        self.assertIn("-an", joined)
        self.assertIn("-pix_fmt yuv420p", joined)

    def test_ken_burns_uses_zoompan(self) -> None:
        still = Still(Path("a.png"), frames=60)
        args = segment_args(still, Path("out.mp4"), 25.0, (1080, 1920), ken_burns=True)
        self.assertIn("zoompan", " ".join(args))

    def test_portrait_size(self) -> None:
        still = Still(Path("a.png"), frames=30)
        joined = " ".join(segment_args(still, Path("out.mp4"), 24.0, (1080, 1920)))
        self.assertIn("scale=1080:1920", joined)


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
