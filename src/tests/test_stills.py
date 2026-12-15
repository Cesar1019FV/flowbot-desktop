import unittest
from pathlib import Path

from media.stills import Still, concat_args, concat_script, segment_args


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


class ConcatTest(unittest.TestCase):
    def test_script_has_exact_durations_and_repeats_last(self) -> None:
        stills = [Still(Path("a.png"), 180), Still(Path("b.png"), 120)]
        script = concat_script(stills, 60.0)

        self.assertTrue(script.startswith("ffconcat version 1.0"))
        self.assertIn("duration 3.000000", script)
        self.assertIn("duration 2.000000", script)
        self.assertEqual(script.count("b.png"), 2)
        self.assertTrue(script.endswith("b.png'\n"))

    def test_concat_args_adds_audio_and_exact_frames(self) -> None:
        args = concat_args(
            Path("list.txt"),
            Path("audio.wav"),
            Path("out.mp4"),
            60.0,
            (1920, 1080),
            5.0,
            300,
        )
        joined = " ".join(args)

        self.assertIn("-f concat -safe 0", joined)
        self.assertIn("-map 0:v:0 -map 1:a:0", joined)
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
