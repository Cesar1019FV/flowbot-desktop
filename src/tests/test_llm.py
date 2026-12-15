import base64
import tempfile
import unittest
from pathlib import Path

from errors import LLMError
from llm.openai_compatible import _data_url, _image_part, _user_content


class ImageContentTest(unittest.TestCase):
    def test_text_only_content_stays_a_string(self) -> None:
        self.assertEqual(_user_content("hola", None), "hola")

    def test_image_is_a_base64_data_url(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "REF.PNG"
            path.write_bytes(b"png-bytes")
            url = _data_url(path)

        prefix, payload = url.split(",", 1)
        self.assertEqual(prefix, "data:image/png;base64")
        self.assertEqual(base64.b64decode(payload), b"png-bytes")

    def test_image_part_matches_the_openai_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ref.jpg"
            path.write_bytes(b"jpg-bytes")
            part = _image_part(path)

        self.assertEqual(part["type"], "image_url")
        self.assertTrue(part["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_user_content_carries_text_and_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ref.webp"
            path.write_bytes(b"webp-bytes")
            content = _user_content("hola", path)

        self.assertIsInstance(content, list)
        self.assertEqual(content[0], {"type": "text", "text": "hola"})
        self.assertEqual(content[1]["type"], "image_url")

    def test_user_content_carries_several_images_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "host.png"
            first.write_bytes(b"host")
            second = Path(tmp) / "style.jpg"
            second.write_bytes(b"style")
            content = _user_content("hola", [first, second])

        self.assertIsInstance(content, list)
        self.assertEqual(len(content), 3)
        self.assertEqual(content[0]["type"], "text")
        self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertTrue(content[2]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_unsupported_image_format_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ref.bmp"
            path.write_bytes(b"bmp-bytes")
            with self.assertRaises(LLMError):
                _data_url(path)

    def test_missing_image_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(LLMError):
                _data_url(Path(tmp) / "no-existe.png")


if __name__ == "__main__":
    unittest.main()
