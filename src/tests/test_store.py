import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from errors import PlanError
from plan import store
from plan.models import ImagePrompt, Phrase, Project, Slot, Transcript, Word


class StoreTest(unittest.TestCase):
    def test_project_can_move_to_another_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "one"
            first.mkdir()
            (first / "input.mp3").write_bytes(b"audio")
            (first / "reference.png").write_bytes(b"ref")
            (first / "styles").mkdir()
            (first / "styles" / "style-01.png").write_bytes(b"style")
            project = Project(work_dir=first, input_path=first / "input.mp3")
            project.reference_image = first / "reference.png"
            project.style_images = [first / "styles" / "style-01.png"]
            store.save(project)

            moved = Path(tmp) / "two"
            shutil.copytree(first, moved)
            loaded = store.load(moved)

        self.assertEqual(loaded.work_dir, moved)
        self.assertEqual(loaded.input_path, moved / "input.mp3")
        self.assertEqual(loaded.reference_image, moved / "reference.png")
        self.assertEqual(loaded.style_images, [moved / "styles" / "style-01.png"])

    def test_load_ignores_the_work_dir_saved_in_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "project"
            folder.mkdir()
            store.save(Project(work_dir=folder, input_path=folder / "input.mp3"))
            data = json.loads((folder / "project.json").read_text(encoding="utf-8"))
            data["work_dir"] = r"C:\otra\ruta"
            (folder / "project.json").write_text(json.dumps(data), encoding="utf-8")

            loaded = store.load(folder)

        self.assertEqual(loaded.work_dir, folder)

    def test_missing_input_falls_back_to_the_normalized_audio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "project"
            folder.mkdir()
            (folder / "audio.wav").write_bytes(b"wav")
            store.save(Project(work_dir=folder, input_path=folder / "input.mp3"))

            loaded = store.load(folder)

        self.assertEqual(loaded.input_path, folder / "audio.wav")

    def test_import_audio_copies_into_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "project"
            folder.mkdir()
            source = Path(tmp) / "outside.mp3"
            source.write_bytes(b"audio")
            project = Project(work_dir=folder, input_path=source)

            target = store.import_audio(project, source)

            self.assertEqual(target, folder / "input.mp3")
            self.assertEqual(target.read_bytes(), b"audio")

    def test_json_stores_relative_paths_and_no_work_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "project"
            folder.mkdir()
            (folder / "input.mp3").write_bytes(b"audio")
            (folder / "reference.png").write_bytes(b"ref")
            project = Project(work_dir=folder, input_path=folder / "input.mp3")
            project.reference_image = folder / "reference.png"
            store.save(project)

            data = json.loads((folder / "project.json").read_text(encoding="utf-8"))

        self.assertNotIn("work_dir", data)
        self.assertEqual(data["input_path"], "input.mp3")
        self.assertEqual(data["reference_image"], "reference.png")

    def test_removing_a_style_keeps_the_other_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            sources = []
            for name in ("a.png", "b.png", "c.png", "d.png", "e.png", "f.png"):
                source = work / name
                source.write_bytes(name.encode("ascii"))
                sources.append(source)

            targets = store.save_style_images(project, sources)
            self.assertEqual(
                [path.name for path in targets],
                [
                    "style-01.png",
                    "style-02.png",
                    "style-03.png",
                    "style-04.png",
                    "style-05.png",
                    "style-06.png",
                ],
            )

            remaining = store.save_style_images(
                project, [targets[0], *targets[2:]]
            )
            self.assertEqual(
                [path.name for path in remaining],
                [
                    "style-01.png",
                    "style-03.png",
                    "style-04.png",
                    "style-05.png",
                    "style-06.png",
                ],
            )
            self.assertFalse(targets[1].exists())
            self.assertTrue(targets[0].exists())
            self.assertTrue(targets[2].exists())

            extra = work / "g.png"
            extra.write_bytes(b"g")
            after = store.save_style_images(project, [*remaining, extra])
            self.assertEqual(
                [path.name for path in after],
                [
                    "style-01.png",
                    "style-03.png",
                    "style-04.png",
                    "style-05.png",
                    "style-06.png",
                    "style-07.png",
                ],
            )

    def test_style_images_are_copied_and_invalidate_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            project.base_pattern = "viejo"
            project.prompts = [ImagePrompt("s001", "prompt", 0, "huella")]
            sources = []
            for index in range(5):
                suffix = ".jpg" if index == 1 else ".png"
                source = work / f"img{index}{suffix}"
                source.write_bytes(f"img{index}".encode("ascii"))
                sources.append(source)

            targets = store.save_style_images(project, sources)

            self.assertEqual(
                [path.name for path in targets],
                [
                    "style-01.png",
                    "style-02.jpg",
                    "style-03.png",
                    "style-04.png",
                    "style-05.png",
                ],
            )
            self.assertTrue(all(path.is_file() for path in targets))
            self.assertEqual(project.base_pattern, "")
            self.assertEqual(project.prompts, [])
            loaded = store.load(work)
            self.assertEqual(
                [path.name for path in loaded.style_images],
                [
                    "style-01.png",
                    "style-02.jpg",
                    "style-03.png",
                    "style-04.png",
                    "style-05.png",
                ],
            )

    def test_reference_images_are_limited_by_config(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            sources = []
            for index in range(11):
                path = work / f"img{index}.png"
                path.write_bytes(b"x")
                sources.append(path)

            targets = store.save_style_images(project, sources[:10])
            self.assertEqual(len(targets), 10)
            self.assertEqual(len(store.load(work).style_images), 10)
            with self.assertRaises(PlanError):
                store.save_style_images(project, sources)
            with self.assertRaises(PlanError):
                store.save_style_images(project, sources[:4])

    def test_reference_range_reads_the_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            sources = []
            for index in range(4):
                path = work / f"img{index}.png"
                path.write_bytes(b"x")
                sources.append(path)

            with patch.dict(
                os.environ,
                {
                    "FLOWBOT_MIN_REFERENCE_IMAGES": "2",
                    "FLOWBOT_MAX_REFERENCE_IMAGES": "3",
                },
            ):
                self.assertEqual(store.save_style_images(project, sources[:2]), [
                    work / "styles" / "style-01.png",
                    work / "styles" / "style-02.png",
                ])
                with self.assertRaises(PlanError):
                    store.save_style_images(project, sources[:4])
                self.assertEqual(
                    len(store.save_style_images(project, sources[:3])), 3
                )

    def test_character_mode_is_saved_and_defaults_to_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            store.save(project)
            data = json.loads((work / "project.json").read_text(encoding="utf-8"))
            self.assertTrue(data["use_character"])
            self.assertGreaterEqual(data["version"], 11)

            project.use_character = False
            store.save(project)
            self.assertFalse(store.load(work).use_character)

            data.pop("use_character")
            (work / "project.json").write_text(json.dumps(data), encoding="utf-8")
            self.assertTrue(store.load(work).use_character)

    def test_toggling_character_invalidates_outputs_but_keeps_the_image(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = Path(tmp) / "ref.png"
            source.write_bytes(b"ref")
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                base_pattern="patrón viejo",
                base_prompt="base vieja",
                base_key="clave",
                prompts=[ImagePrompt("s001", "prompt viejo")],
            )
            saved = store.save_reference(project, source)

            store.set_character_enabled(project, False)

            loaded = store.load(work)
            self.assertFalse(loaded.use_character)
            self.assertEqual(loaded.reference_image, saved)
            self.assertTrue(saved.is_file())
            self.assertEqual(loaded.base_pattern, "")
            self.assertEqual(loaded.base_prompt, "")
            self.assertEqual(loaded.base_key, "")
            self.assertEqual(loaded.prompts, [])

    def test_reactivating_character_does_not_delete_the_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            source = Path(tmp) / "ref.png"
            source.write_bytes(b"ref")
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            saved = store.save_reference(project, source)
            store.set_character_enabled(project, False)

            store.set_character_enabled(project, True)

            loaded = store.load(work)
            self.assertTrue(loaded.use_character)
            self.assertEqual(loaded.reference_image, saved)
            self.assertTrue(saved.is_file())

    def test_clear_style_images_removes_the_copies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            sources = []
            for index in range(5):
                source = work / f"uno{index}.png"
                source.write_bytes(b"uno")
                sources.append(source)
            targets = store.save_style_images(project, sources)

            store.clear_style_images(project)

            self.assertEqual(project.style_images, [])
            self.assertTrue(all(not target.exists() for target in targets))
            self.assertEqual(store.load(work).style_images, [])

    def test_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                video_title="Título de prueba",
                video_info="tono épico",
                base_prompt="BASE PROMPT",
                base_pattern="PATRÓN BASE",
            )
            store.save(project)

            loaded = store.load(work)
            self.assertEqual(loaded.work_dir, work)
            self.assertEqual(len(loaded.zones), 3)
            self.assertEqual(loaded.fps, 60.0)
            self.assertEqual(loaded.zones[0].values(), (1.0, 2.0, 3.0))
            self.assertEqual(loaded.video_title, "Título de prueba")
            self.assertEqual(loaded.video_info, "tono épico")
            self.assertEqual(loaded.base_prompt, "BASE PROMPT")
            self.assertEqual(loaded.base_pattern, "PATRÓN BASE")

    def test_old_template_provider_migrates_to_openai(self) -> None:
        project = Project.from_dict(
            {
                "work_dir": ".",
                "input_path": "a.mp3",
                "provider": "template",
            }
        )
        self.assertEqual(project.provider, "openai")

    def test_phrases_and_tail_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                phrases=[Phrase("p001", 0.0, 2.0, "hola", "fast")],
                slots=[Slot("s001", 1, 0.0, 2.0, 120, "hola", "0s-30s", True)],
                rhythm_key="k",
            )
            store.save(project)

            loaded = store.load(work)
            self.assertEqual(loaded.phrases[0].pace, "fast")
            self.assertTrue(loaded.slots[0].tail)
            self.assertEqual(loaded.rhythm_key, "k")

    def test_images_and_missing_slots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            slot = Slot("s001", 1, 0.0, 3.0, 90, "texto")
            project = Project(work_dir=work, input_path=Path("audio.mp3"), slots=[slot])

            self.assertFalse(store.image_exists(project, slot))
            self.assertEqual(store.missing_slots(project), [slot])

            image = project.image_path(slot)
            image.parent.mkdir(parents=True, exist_ok=True)
            image.write_bytes(b"png")
            self.assertTrue(store.image_exists(project, slot))
            self.assertEqual(store.missing_slots(project), [])

    def test_transcript_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Project(work_dir=Path(tmp), input_path=Path("audio.mp3"))
            transcript = Transcript(
                "es", 4.0, [Word(0.0, 0.5, "hola")], "hola", model="small", cache_key="k"
            )
            store.save_transcript(project, transcript)

            loaded = store.load_transcript(project)
            self.assertEqual(loaded.language, "es")
            self.assertEqual(loaded.words[0].text, "hola")
            self.assertEqual(loaded.cache_key, "k")

    def test_reference_image_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            reference = work / "reference.png"
            reference.write_bytes(b"png")
            project = Project(
                work_dir=work, input_path=Path("audio.mp3"), reference_image=reference
            )
            store.save(project)

            loaded = store.load(work)
            self.assertEqual(loaded.reference_image, reference)

    def test_reference_is_copied_into_the_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "retrato.JPG"
            source.write_bytes(b"image")
            work = Path(tmp) / "proyecto"
            project = Project(work_dir=work, input_path=Path("audio.mp3"))

            saved = store.save_reference(project, source)

            self.assertEqual(saved, work / "reference.jpg")
            self.assertEqual(saved.read_bytes(), b"image")
            self.assertEqual(store.load(work).reference_image, saved)

    def test_saving_a_new_reference_removes_the_old_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            first = Path(tmp) / "uno.png"
            first.write_bytes(b"one")
            second = Path(tmp) / "dos.webp"
            second.write_bytes(b"two")

            old = store.save_reference(project, first)
            new = store.save_reference(project, second)

            self.assertFalse(old.exists())
            self.assertEqual(new, work / "reference.webp")
            self.assertTrue(new.exists())

    def test_clear_reference_removes_the_project_copy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            source = Path(tmp) / "uno.png"
            source.write_bytes(b"one")
            saved = store.save_reference(project, source)

            store.clear_reference(project)

            self.assertIsNone(store.load(work).reference_image)
            self.assertFalse(saved.exists())
            self.assertTrue(source.exists())

    def test_reference_change_invalidates_base_pattern_and_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                style="estilo viejo",
                base_prompt="base viejo",
                base_pattern="patrón viejo",
                prompts=[ImagePrompt("s001", "prompt viejo")],
            )
            source = Path(tmp) / "nueva.png"
            source.write_bytes(b"png")

            store.save_reference(project, source, invalidate=True)

            loaded = store.load(work)
            self.assertEqual(loaded.style, "estilo viejo")
            self.assertEqual(loaded.base_pattern, "")
            self.assertEqual(loaded.prompts, [])
            self.assertEqual(loaded.base_prompt, "")

    def test_reference_rejects_unsupported_format(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(work_dir=work, input_path=Path("audio.mp3"))
            source = Path(tmp) / "ref.bmp"
            source.write_bytes(b"bmp")

            with self.assertRaises(PlanError):
                store.save_reference(project, source)

    def test_reference_can_be_saved_without_invalidating(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                style="estilo viejo",
                base_prompt="base viejo",
                base_pattern="patrón viejo",
                prompts=[ImagePrompt("s001", "prompt viejo")],
            )
            source = Path(tmp) / "nueva.png"
            source.write_bytes(b"png")

            store.save_reference(project, source)

            loaded = store.load(work)
            self.assertEqual(loaded.style, "estilo viejo")
            self.assertEqual(loaded.base_prompt, "base viejo")
            self.assertEqual(loaded.base_pattern, "patrón viejo")
            self.assertEqual(len(loaded.prompts), 1)

    def test_clear_reference_invalidates_base_pattern_and_prompts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "proyecto"
            project = Project(
                work_dir=work,
                input_path=Path("audio.mp3"),
                style="estilo viejo",
                base_prompt="base viejo",
                base_pattern="patrón viejo",
                prompts=[ImagePrompt("s001", "prompt viejo")],
            )
            source = Path(tmp) / "nueva.png"
            source.write_bytes(b"png")
            store.save_reference(project, source)

            store.clear_reference(project)

            loaded = store.load(work)
            self.assertIsNone(loaded.reference_image)
            self.assertEqual(loaded.style, "estilo viejo")
            self.assertEqual(loaded.base_pattern, "")
            self.assertEqual(loaded.prompts, [])
            self.assertEqual(loaded.base_prompt, "")


if __name__ == "__main__":
    unittest.main()
