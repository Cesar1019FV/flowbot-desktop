import json
import tempfile
import unittest
from pathlib import Path

from ui import state


class UiStateTest(unittest.TestCase):
    def test_defaults_when_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data = state.load(Path(tmp) / "ui.json")

        self.assertEqual(data["input"]["fps"], "60")
        self.assertEqual(data["input"]["zones"], ["1–3", "1–5", "3–5"])
        self.assertEqual(data["input"]["title"], "")
        self.assertEqual(data["reference"]["image"], "")
        self.assertEqual(data["images"]["provider"], "openai")

    def test_roundtrip_and_merge_keeps_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.json"
            state.save(
                {
                    "input": {"work_dir": "C:/proyecto", "language": "es"},
                    "recent_projects": ["C:/proyecto", "C:/otro"],
                },
                path,
            )
            data = state.load(path)

        self.assertEqual(data["input"]["work_dir"], "C:/proyecto")
        self.assertEqual(data["input"]["language"], "es")
        self.assertEqual(data["input"]["fps"], "60")
        self.assertEqual(data["recent_projects"], ["C:/proyecto", "C:/otro"])

    def test_corrupt_file_returns_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.json"
            path.write_text("{esto no es json", encoding="utf-8")
            data = state.load(path)

        self.assertEqual(data["input"]["aspect"], "16:9")

    def test_atomic_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.json"
            state.save({"version": 2, "last_tab": 2}, path)

            self.assertTrue(path.exists())
            self.assertFalse((Path(tmp) / "ui.tmp").exists())
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["last_tab"], 2)

    def test_recent_projects_are_sanitized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ui.json"
            path.write_text(
                json.dumps({"recent_projects": ["a", 3, None, "b", "c", "d", "e", "f", "g", "h", "i", "j", "k", "l"]}),
                encoding="utf-8",
            )
            data = state.load(path)

        self.assertNotIn(3, data["recent_projects"])
        self.assertLessEqual(len(data["recent_projects"]), 12)


if __name__ == "__main__":
    unittest.main()
