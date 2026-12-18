import tempfile
import unittest
from pathlib import Path

from plan import blocks
from plan.models import ImagePrompt, Project, Slot


def make_project(
    tmp: str,
    count: int,
    batch: int = 20,
    with_prompts: bool = True,
) -> Project:
    slots = [
        Slot(f"s{i:03d}", i, i * 3.0, i * 3.0 + 3.0, 90, f"texto {i}")
        for i in range(1, count + 1)
    ]
    prompts = (
        [ImagePrompt(slot.id, f"descripción {slot.index}", 0) for slot in slots]
        if with_prompts
        else []
    )
    return Project(
        work_dir=Path(tmp),
        input_path=Path(tmp) / "a.mp3",
        slots=slots,
        prompts=prompts,
        batch_size=batch,
    )


def split_block(block: blocks.Block) -> tuple[str, list[str]]:
    header, body = block.text.split("\n\n", 1)
    return header, [line for line in body.splitlines() if line.strip()]


class BlocksTest(unittest.TestCase):
    def test_forty_scenes_make_two_blocks_of_twenty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 40))

        self.assertEqual([block.number for block in result], [1, 2])
        self.assertEqual(
            [block.label for block in result],
            ["Bloque 1 · s001–s020", "Bloque 2 · s021–s040"],
        )
        for block in result:
            header, lines = split_block(block)
            self.assertIn("INSTRUCTIONS FOR FLOW", header)
            self.assertIn("Generate exactly 20 images", header)
            self.assertEqual(len(lines), 20)
            self.assertTrue(lines[0].startswith("s"))
            self.assertIn(": descripción", block.text)

        first_header, first_lines = split_block(result[0])
        self.assertIn("scenes s001 to s020", first_header)
        self.assertEqual(first_lines[0], "s001: descripción 1")
        self.assertNotIn("s021:", result[0].text)
        self.assertIn("s021: descripción 21", result[1].text)
        self.assertNotIn("s040:", result[0].text)

    def test_remainder_makes_a_smaller_last_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 45))

        self.assertEqual(len(result), 3)
        self.assertEqual(result[-1].label, "Bloque 3 · s041–s045")
        header, lines = split_block(result[-1])
        self.assertIn("Generate exactly 5 images", header)
        self.assertIn("scenes s041 to s045", header)
        self.assertEqual(len(lines), 5)
        self.assertEqual(result[-1].size, 5)

    def test_twenty_is_used_even_if_the_project_says_otherwise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 15, batch=7))

        self.assertEqual([block.size for block in result], [15])
        self.assertEqual(result[0].label, "Bloque 1 · s001–s015")

    def test_hundred_scenes_make_five_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 100))

        self.assertEqual(len(result), 5)
        self.assertEqual(result[-1].label, "Bloque 5 · s081–s100")
        self.assertTrue(all(block.size == 20 for block in result))

    def test_hundred_three_scenes_make_six_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 103))

        self.assertEqual([block.size for block in result], [20] * 5 + [3])
        self.assertEqual(result[-1].label, "Bloque 6 · s101–s103")
        header, _lines = split_block(result[-1])
        self.assertIn("Generate exactly 3 images", header)
        self.assertIn("scenes s101 to s103", header)

    def test_three_hundred_scenes_make_fifteen_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 300))

        self.assertEqual(len(result), 15)
        self.assertEqual(result[-1].label, "Bloque 15 · s281–s300")

    def test_without_prompts_returns_no_blocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 3, with_prompts=False))

        self.assertEqual(result, [])

    def test_prompt_whitespace_is_collapsed_to_one_paragraph(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 1)
            project.prompts[0].prompt = "primera\n  línea   con espacios"
            result = blocks.build_blocks(project)

        self.assertIn("s001: primera línea con espacios", result[0].text)

    def test_flow_instruction_mentions_scene_ids_and_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 2)
            project.reference_image = Path(tmp) / "reference.png"
            project.reference_image.write_bytes(b"png")
            result = blocks.build_blocks(project)

        header, _lines = split_block(result[0])
        self.assertIn('"s001:"', header)
        self.assertIn("scene id", header)
        self.assertIn("attached character image", header)
        self.assertIn("never inside the picture", header)

    def test_flow_instruction_mentions_reference_images_and_palette(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 2)
            style = Path(tmp) / "style-01.png"
            style.write_bytes(b"png")
            project.style_images = [style]
            result = blocks.build_blocks(project)

        header, _lines = split_block(result[0])
        self.assertIn("attached reference images", header)
        self.assertIn("scenery", header)
        self.assertIn("without copying poses or framing", header)
        self.assertIn("similar color palette", header)

    def test_flow_instruction_without_character_omits_character_anchor(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 2)
            project.use_character = False
            host = Path(tmp) / "reference.png"
            host.write_bytes(b"png")
            ref = Path(tmp) / "ref.png"
            ref.write_bytes(b"png")
            project.reference_image = host
            project.style_images = [ref]
            result = blocks.build_blocks(project)

        header, _lines = split_block(result[0])
        self.assertNotIn("attached character image", header)
        self.assertIn("Keep the same visual style in every image.", header)
        self.assertIn("attached reference images", header)
        self.assertIn("similar color palette", header)

    def test_flow_instruction_omits_the_reference_when_there_is_none(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            result = blocks.build_blocks(make_project(tmp, 2))

        header, _lines = split_block(result[0])
        self.assertNotIn("attached character image", header)


if __name__ == "__main__":
    unittest.main()
