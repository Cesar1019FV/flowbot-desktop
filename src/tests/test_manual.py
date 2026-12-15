import tempfile
import unittest
from pathlib import Path

from flow import manual


class ManualExportTest(unittest.TestCase):
    def test_export_writes_one_file_per_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = manual.export(Path(tmp), ["bloque uno", "bloque dos"])

            self.assertEqual(
                [path.name for path in files],
                ["prompts_bloque_01.txt", "prompts_bloque_02.txt"],
            )
            self.assertEqual(files[0].read_text(encoding="utf-8"), "bloque uno\n")
            self.assertEqual(files[1].read_text(encoding="utf-8"), "bloque dos\n")
            readme = (Path(tmp) / "LEEME.txt").read_text(encoding="utf-8")
            self.assertIn("instrucción para Flow", readme)
            self.assertIn("patrón base", readme)

    def test_export_keeps_the_block_paragraphs(self) -> None:
        block = "INSTRUCTIONS FOR FLOW: generate two images.\n\ns001: uno\ns002: dos"
        with tempfile.TemporaryDirectory() as tmp:
            files = manual.export(Path(tmp), [block])
            self.assertEqual(files[0].read_text(encoding="utf-8"), block + "\n")


if __name__ == "__main__":
    unittest.main()
