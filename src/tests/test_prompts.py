import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import config
from errors import LLMError, StopRequested
from llm.base import extract_json
from plan import prompts
from plan.models import Project, Slot, Transcript, Word


def scene_prompt(text: str) -> str:
    return (
        f"Shot of the host character illustrating {text} with a clear gesture, "
        "simple background, same palette and lighting"
    )


class FakeLLM:
    name = "ollama"

    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "neon noir, rain, 35mm"}
        if "visual base pattern" in system or "style paragraph" in system:
            return {"base_pattern": "REFERENCE DESCRIPTION"}
        payload = json.loads(user)
        return {
            "prompts": [
                {"slot_id": slot["slot_id"], "prompt": scene_prompt(slot["text"])}
                for slot in payload["slots"]
            ]
        }

    def text(self, system: str, user: str, image=None) -> str:
        return ""


class PartialFakeLLM(FakeLLM):
    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "s"}
        return {"prompts": [{"slot_id": "s001", "prompt": scene_prompt("the idea")}]}


class ReferenceFakeLLM(FakeLLM):
    def __init__(self) -> None:
        self.images: list = []

    def json(self, system: str, user: str, image=None):
        self.images.append(image)
        return super().json(system, user, image=image)


class RejectingVisionLLM(FakeLLM):
    def json(self, system: str, user: str, image=None):
        if image is not None:
            raise LLMError("image input is not supported")
        return super().json(system, user)


class PayloadFakeLLM(FakeLLM):
    def __init__(self) -> None:
        self.payloads: list[dict] = []

    def json(self, system: str, user: str, image=None):
        self.payloads.append(json.loads(user))
        return super().json(system, user, image=image)


class RecordingLLM(FakeLLM):
    def __init__(self) -> None:
        self.systems: list[str] = []
        self.images: list = []

    def json(self, system: str, user: str, image=None):
        self.systems.append(system)
        self.images.append(image)
        return super().json(system, user, image=image)


class RejectingAllLLM(FakeLLM):
    def json(self, system: str, user: str, image=None):
        raise LLMError("sin proveedor")


class StopAfterFirstBatchLLM(FakeLLM):
    def __init__(self, stop: threading.Event) -> None:
        self.stop = stop
        self.calls = 0

    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "s"}
        self.calls += 1
        result = super().json(system, user, image=image)
        self.stop.set()
        return result


def make_project(tmp: str, count: int = 45, batch: int = 20) -> Project:
    slots = [
        Slot(f"s{i:03d}", i, i * 3.0, i * 3.0 + 3.0, 90, f"texto {i}")
        for i in range(1, count + 1)
    ]
    return Project(work_dir=Path(tmp), input_path=Path(tmp) / "a.mp3", slots=slots, batch_size=batch)


class PromptsTest(unittest.TestCase):
    def test_batches_of_twenty(self) -> None:
        batches = prompts.build_batches(make_project(".").slots, 20)
        self.assertEqual([len(batch) for batch in batches], [20, 20, 5])

    def test_hundred_scenes_make_five_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=100)
            batches = prompts.build_batches(project.slots, config.BATCH_SIZE)
            self.assertEqual([len(batch) for batch in batches], [20] * 5)

    def test_remainder_goes_to_the_last_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=103)
            batches = prompts.build_batches(project.slots, config.BATCH_SIZE)
            self.assertEqual([len(batch) for batch in batches], [20] * 5 + [3])

    def test_three_hundred_scenes_make_fifteen_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=300)
            batches = prompts.build_batches(project.slots, config.BATCH_SIZE)
            self.assertEqual(len(batches), 15)

    def test_generate_uses_twenty_even_if_the_project_says_otherwise(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=45, batch=7)
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 9, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertEqual([len(payload["slots"]) for payload in batches], [20, 20, 5])

    def test_stop_between_batches_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=45)
            stop = threading.Event()
            llm = StopAfterFirstBatchLLM(stop)

            with self.assertRaises(StopRequested):
                prompts.generate(project, Transcript("es", 9, [], "x"), llm, stop=stop)

            self.assertEqual(llm.calls, 1)

    def test_template_prompt_is_english_and_never_narrates(self) -> None:
        slot = Slot("s001", 1, 0, 3, 90, "un faro al amanecer", kind="scene")
        text = prompts.template_prompt(slot, "cinematic", "16:9")
        self.assertIn("wide establishing shot", text)
        self.assertNotIn("faro", text)
        self.assertIn("cinematic", text)
        self.assertIn("16:9 horizontal", text)
        self.assertNotIn("no text", text)

    def test_template_prompt_is_vertical_for_nine_by_sixteen(self) -> None:
        slot = Slot("s001", 1, 0, 3, 90, "un faro", kind="scene")
        text = prompts.template_prompt(slot, "cinematic", "9:16")
        self.assertIn("9:16 vertical", text)
        self.assertNotIn("horizontal", text)

    def test_llm_prompts_cover_every_slot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            transcript = Transcript("es", 200, [Word(0, 1, "hola")], "hola")
            base, items = prompts.generate(project, transcript, FakeLLM())

            self.assertEqual(len(items), len(project.slots))
            self.assertEqual({item.slot_id for item in items}, {slot.id for slot in project.slots})
            self.assertIn("neon", base)
            self.assertTrue(items[0].prompt.startswith("neon"))
            self.assertIn("Shot of", items[0].prompt)

    def test_missing_prompts_fall_back_to_english_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            transcript = Transcript("es", 9, [], "x")
            _, items = prompts.generate(project, transcript, PartialFakeLLM())

            self.assertIn("Shot of", items[0].prompt)
            self.assertIn("host character", items[1].prompt)
            self.assertNotIn("texto 2", items[1].prompt)
            self.assertIn("16:9 horizontal", items[1].prompt)

    def test_reference_image_reaches_style_and_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=3)
            project.reference_image = reference
            llm = ReferenceFakeLLM()

            base, items = prompts.generate(project, Transcript("es", 9, [], "x"), llm)

            self.assertIn("REFERENCE", base)
            self.assertEqual(len(items), 3)
            self.assertGreaterEqual(len(llm.images), 2)
            self.assertTrue(
                all(
                    paths == [reference]
                    for paths in llm.images
                )
            )

    def test_missing_reference_falls_back_to_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.reference_image = Path(tmp) / "no-existe.png"
            llm = ReferenceFakeLLM()
            logs: list[str] = []

            _, items = prompts.generate(
                project, Transcript("es", 6, [], "x"), llm, log=logs.append
            )

            self.assertEqual(len(items), 2)
            self.assertTrue(all(path is None for path in llm.images))
            self.assertTrue(any("no existe" in message for message in logs))

    def test_image_failure_retries_without_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=2)
            project.reference_image = reference
            logs: list[str] = []

            base, items = prompts.generate(
                project, Transcript("es", 6, [], "x"), RejectingVisionLLM(), log=logs.append
            )

            self.assertIn("REFERENCE", base)
            self.assertEqual(len(items), 2)
            self.assertTrue(any("imágenes de referencia" in message for message in logs))
            self.assertIn("similar color palette", base)

    def test_every_prompt_starts_with_the_base_pattern(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=3)
            project.reference_image = reference

            base, items = prompts.generate(
                project, Transcript("es", 9, [], "x"), FakeLLM()
            )

            for item in items:
                self.assertTrue(item.prompt.startswith("REFERENCE DESCRIPTION"))
                self.assertIn("Shot of", item.prompt)
                self.assertTrue(item.prompt.endswith("16:9 horizontal."))

    def test_scene_payload_has_no_durations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=2)
            project.reference_image = reference
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 6, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertTrue(batches)
            slots = batches[0]["slots"]
            self.assertTrue(all("duration_seconds" not in slot for slot in slots))
            self.assertTrue(all("kind" in slot and "text" in slot for slot in slots))

    def test_prompts_system_allows_english_text(self) -> None:
        self.assertIn("English text is allowed", prompts.PROMPTS_SYSTEM)
        self.assertIn("Do not mention durations", prompts.PROMPTS_SYSTEM)

    def test_prompts_system_is_a_storyboard(self) -> None:
        text = " ".join(prompts.PROMPTS_SYSTEM.split())
        self.assertIn("FRAGMENT of the narration", text)
        self.assertIn("looks at the camera", text)
        self.assertIn("visual metaphors", text)
        self.assertIn("Never copy the narration", text)

    def test_prompts_system_mentions_the_working_title(self) -> None:
        text = " ".join(prompts.PROMPTS_SYSTEM.split())
        self.assertIn("video_title", text)
        self.assertIn("thematic north star", text)
        self.assertIn("Never render the title as on-image text", text)

    def test_base_pattern_system_uses_the_host_and_guest_format(self) -> None:
        text = " ".join(prompts.BASE_PATTERN_SYSTEM.split())
        self.assertIn("Recurring host character", text)
        self.assertIn("when they appear", text)
        self.assertIn("matching the reference image style", text)

    def test_reference_system_prompt_uses_the_configured_maximum(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=1)
            llm = RecordingLLM()
            with patch.dict(os.environ, {"FLOWBOT_MAX_REFERENCE_IMAGES": "7"}):
                prompts.generate_base_prompt(
                    project, Transcript("es", 6, [], "x"), llm, "", lambda _message: None
                )

        self.assertIn("up to 7 reference images", llm.systems[0])
        self.assertNotIn("up to 10", llm.systems[0])

    def test_legacy_cinematic_style_is_discarded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=1)
            project.style = config.LEGACY_FALLBACK_STYLE

            self.assertTrue(prompts.clean_legacy_style(project))

            self.assertEqual(project.style, "")

    def test_batch_payload_carries_the_whole_story(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            llm = PayloadFakeLLM()
            transcript = Transcript("es", 6, [], "la historia completa")

            prompts.generate(project, transcript, llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertTrue(batches)
            self.assertTrue(all(payload["story"] == "la historia completa" for payload in batches))
            self.assertTrue(all(payload["batch"] == 1 for payload in batches))
            self.assertTrue(all(payload["batch_count"] == 1 for payload in batches))

    def test_video_info_is_sent_as_tone(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.video_info = "tono épico para Instagram"
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 6, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertTrue(batches)
            self.assertTrue(
                all(payload.get("tone") == "tono épico para Instagram" for payload in batches)
            )

    def test_base_prompt_uses_ai_and_reference(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=2)
            project.reference_image = reference
            llm = ReferenceFakeLLM()

            base = prompts.generate_base_prompt(
                project,
                Transcript("es", 6, [], "x"),
                llm,
                "cinematic",
                lambda _message: None,
            )

            self.assertIn("REFERENCE DESCRIPTION", base)
            self.assertIn("similar color palette", base)
            self.assertEqual(llm.images[-1], [reference])

    def test_base_prompt_falls_back_to_template(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)

            base = prompts.generate_base_prompt(
                project,
                Transcript("es", 6, [], "x"),
                RejectingAllLLM(),
                "cinematic",
                lambda _message: None,
            )

            self.assertIn("cinematic", base)
            self.assertIn("consistent color palette", base)
            self.assertIn("similar color palette", base)

    def test_base_prompt_with_rejected_image_retries_without_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project = make_project(tmp, count=2)
            project.reference_image = reference
            logs: list[str] = []

            base = prompts.generate_base_prompt(
                project,
                Transcript("es", 6, [], "x"),
                RejectingVisionLLM(),
                "cinematic",
                logs.append,
            )

            self.assertIn("REFERENCE DESCRIPTION", base)
            self.assertIn("similar color palette", base)
            self.assertTrue(any("imágenes de referencia" in message for message in logs))

    def test_template_provider_gets_a_template_base_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.reference_image = Path(tmp) / "reference.png"
            project.reference_image.write_bytes(b"png")
            template = type("Template", (), {"name": "template"})()

            base = prompts.generate_base_prompt(
                project,
                Transcript("es", 6, [], "x"),
                template,
                "cinematic",
                lambda _message: None,
            )

            self.assertIn("cinematic", base)
            self.assertIn("reference image", base)
            self.assertIn("similar color palette", base)

class FlakyLLM(FakeLLM):
    """Se come el último slot del primer intento y lo devuelve en el reintento."""

    def __init__(self) -> None:
        self.sizes: list[int] = []

    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "s"}
        payload = json.loads(user)
        slots = payload["slots"]
        self.sizes.append(len(slots))
        if len(self.sizes) == 1:
            slots = slots[:-1]
        return {
            "prompts": [
                {"slot_id": slot["slot_id"], "prompt": scene_prompt("the idea")}
                for slot in slots
            ]
        }


class SloppyIdsLLM(FakeLLM):
    """Devuelve los ids sin la «s» y sin ceros a la izquierda."""

    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "s"}
        payload = json.loads(user)
        return {
            "prompts": [
                {
                    "slot_id": "".join(char for char in slot["slot_id"] if char.isdigit()),
                    "prompt": scene_prompt("the idea"),
                }
                for slot in payload["slots"]
            ]
        }


class CountingLLM(FakeLLM):
    def __init__(self) -> None:
        self.batches = 0
        self.payloads: list[dict] = []

    def json(self, system: str, user: str, image=None):
        if "visual bible" in system:
            return {"style": "s"}
        payload = json.loads(user)
        if "slots" in payload:
            self.batches += 1
            self.payloads.append(payload)
        return super().json(system, user, image=image)


class MultiImageLLM(FakeLLM):
    def __init__(self) -> None:
        self.images: list = []

    def json(self, system: str, user: str, image=None):
        self.images.append(image)
        return super().json(system, user, image=image)


class RejectMultiLLM(FakeLLM):
    def __init__(self) -> None:
        self.images: list = []

    def json(self, system: str, user: str, image=None):
        self.images.append(image)
        if isinstance(image, list) and len(image) > 1:
            raise LLMError("too many images")
        return super().json(system, user, image=image)


class StyleImagesTest(unittest.TestCase):
    def _project(self, tmp: str):
        project = make_project(tmp, count=2)
        host = Path(tmp) / "reference.png"
        host.write_bytes(b"host")
        styles = [Path(tmp) / "style-01.png", Path(tmp) / "style-02.png"]
        for path in styles:
            path.write_bytes(b"style")
        project.reference_image = host
        project.style_images = styles
        return project, host, styles

    def test_vision_gets_character_first_then_examples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, host, styles = self._project(tmp)
            llm = MultiImageLLM()

            base = prompts.generate_base_prompt(
                project, Transcript("es", 6, [], "x"), llm, "", lambda _message: None
            )

            self.assertEqual(llm.images[0], [host, *styles])
            self.assertIn("reference images", base.lower())
            self.assertIn("similar color palette", base.lower())

    def test_base_key_changes_with_the_examples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, _host, _styles = self._project(tmp)
            transcript = Transcript("es", 6, [], "x")
            without = prompts._base_key(
                Project(
                    work_dir=project.work_dir,
                    input_path=project.input_path,
                    reference_image=project.reference_image,
                ),
                transcript,
            )

            self.assertNotEqual(without, prompts._base_key(project, transcript))

    def test_style_only_project_uses_the_examples(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            styles = [Path(tmp) / "uno.png", Path(tmp) / "dos.png"]
            for path in styles:
                path.write_bytes(b"style")
            project.style_images = styles
            llm = MultiImageLLM()

            base = prompts.generate_base_prompt(
                project, Transcript("es", 6, [], "x"), llm, "", lambda _message: None,
                reference=None,
            )

            self.assertEqual(llm.images[0], styles)
            self.assertIn("reference images", base.lower())
            self.assertIn("similar color palette", base.lower())

    def test_rejected_multi_image_falls_back_to_the_character(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, host, _styles = self._project(tmp)
            logs: list[str] = []
            llm = RejectMultiLLM()

            base = prompts.generate_base_prompt(
                project, Transcript("es", 6, [], "x"), llm, "", logs.append
            )

            self.assertTrue(base)
            self.assertEqual(llm.images[1], [host])
            self.assertTrue(
                any("imágenes de referencia" in message for message in logs)
            )


class NoCharacterTest(unittest.TestCase):
    def _project(self, tmp: str):
        project = make_project(tmp, count=2)
        host = Path(tmp) / "reference.png"
        host.write_bytes(b"host")
        refs = [Path(tmp) / f"ref-{index}.png" for index in range(1, 4)]
        for path in refs:
            path.write_bytes(b"ref")
        project.use_character = False
        project.reference_image = host
        project.style_images = refs
        return project, host, refs

    def test_without_character_ignores_host_and_uses_reference_images(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, host, refs = self._project(tmp)
            llm = RecordingLLM()

            base = prompts.generate_base_prompt(
                project, Transcript("es", 6, [], "x"), llm, "", lambda _message: None
            )

            self.assertEqual(llm.images[0], refs)
            self.assertNotIn(host, llm.images[0])
            self.assertIn("reference images", base.lower())
            self.assertIn("similar color palette", base.lower())
            self.assertNotIn("host character", base.lower())
            self.assertIn("no mandatory protagonist", llm.systems[0].lower())

    def test_character_toggle_changes_the_base_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, _host, _refs = self._project(tmp)
            transcript = Transcript("es", 6, [], "x")
            project.use_character = True
            with_character = prompts._base_key(project, transcript)
            project.use_character = False
            without_character = prompts._base_key(project, transcript)

            self.assertNotEqual(with_character, without_character)

    def test_template_prompts_without_character_never_mention_a_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            project.use_character = False
            project.style = "cinematic"
            template = type("Template", (), {"name": "template"})()

            base, items = prompts.generate(
                project, Transcript("es", 9, [], "x"), template
            )

            self.assertNotIn("host character", base.lower())
            self.assertIn("similar color palette", base.lower())
            self.assertTrue(
                all("host character" not in item.prompt.lower() for item in items)
            )
            self.assertTrue(
                all("similar color palette" in item.prompt.lower() for item in items)
            )

    def test_no_character_system_prompt_does_not_force_a_host(self) -> None:
        self.assertNotIn("host character", prompts.PROMPTS_NO_CHARACTER_SYSTEM.lower())
        self.assertIn("no fixed host", prompts.PROMPTS_NO_CHARACTER_SYSTEM.lower())
        self.assertIn("similar color palette", prompts.PROMPTS_NO_CHARACTER_SYSTEM.lower())

    def test_character_prompts_include_the_palette_rule(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            reference = Path(tmp) / "reference.png"
            reference.write_bytes(b"png")
            project.reference_image = reference

            base, items = prompts.generate(
                project, Transcript("es", 6, [], "x"), FakeLLM()
            )

            self.assertIn("similar color palette", base.lower())
            self.assertTrue(
                all("similar color palette" in item.prompt.lower() for item in items)
            )

    def test_reference_images_are_capped_at_ten(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=1)
            paths = []
            for index in range(11):
                path = Path(tmp) / f"ref-{index}.png"
                path.write_bytes(b"ref")
                paths.append(path)
            project.style_images = paths

            self.assertEqual(len(prompts._reference_images(project)), 10)

    def test_batch_payload_marks_when_there_is_no_fixed_character(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.use_character = False
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 6, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertTrue(batches)
            self.assertTrue(all(payload["fixed_character"] is False for payload in batches))


class PayloadWindowTest(unittest.TestCase):
    def test_batch_payload_carries_the_working_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.video_title = "Why do cats purr?"
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 6, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertTrue(batches)
            self.assertTrue(
                all(payload.get("video_title") == "Why do cats purr?" for payload in batches)
            )

    def test_context_before_and_after_around_the_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=45)
            llm = PayloadFakeLLM()

            prompts.generate(project, Transcript("es", 200, [], "x"), llm)

            batches = [payload for payload in llm.payloads if "slots" in payload]
            self.assertEqual(batches[0]["context_before"], [])
            self.assertEqual(
                batches[0]["context_after"], ["texto 21", "texto 22", "texto 23"]
            )
            self.assertEqual(
                batches[1]["context_before"], ["texto 18", "texto 19", "texto 20"]
            )
            self.assertEqual(
                batches[1]["context_after"], ["texto 41", "texto 42", "texto 43"]
            )
            self.assertEqual(batches[2]["context_after"], [])


class RetryTest(unittest.TestCase):
    def test_missing_slots_are_retried_with_only_those(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            llm = FlakyLLM()

            _, items = prompts.generate(project, Transcript("es", 9, [], "x"), llm)

            self.assertEqual(llm.sizes, [3, 1])
            self.assertTrue(all("Shot of" in item.prompt for item in items))
            self.assertTrue(items[-1].prompt.startswith("s."))

    def test_numeric_ids_match_padded_slot_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)

            _, items = prompts.generate(
                project, Transcript("es", 9, [], "x"), SloppyIdsLLM()
            )

            self.assertTrue(all("Shot of" in item.prompt for item in items))


class ReuseTest(unittest.TestCase):
    def test_regenerate_one_returns_a_single_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            transcript = Transcript("es", 9, [], "x")

            item = prompts.regenerate_one(project, transcript, FakeLLM(), project.slots[1])

            self.assertEqual(item.slot_id, "s002")
            self.assertIn("Shot of", item.prompt)
            self.assertTrue(item.fingerprint)
            self.assertTrue(project.base_pattern)

    def _run(self, project, transcript, llm):
        base, items = prompts.generate(project, transcript, llm)
        project.base_pattern = base
        project.prompts = items
        return base, items

    def test_prompts_are_reused_when_nothing_changed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            transcript = Transcript("es", 9, [], "x")
            llm = CountingLLM()
            base, items = self._run(project, transcript, llm)
            calls = llm.batches

            again_base, again = prompts.generate(project, transcript, llm)

            self.assertEqual(llm.batches, calls)
            self.assertEqual(again_base, base)
            self.assertEqual([item.prompt for item in again], [item.prompt for item in items])

    def test_changing_one_scene_regenerates_only_its_neighbourhood(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=6)
            transcript = Transcript("es", 18, [], "x")
            llm = CountingLLM()
            self._run(project, transcript, llm)
            calls = llm.batches

            project.slots[0].text = "un texto completamente distinto"
            prompts.generate(project, transcript, llm)

            self.assertEqual(llm.batches, calls + 1)
            self.assertEqual(
                [slot["slot_id"] for slot in llm.payloads[-1]["slots"]],
                ["s001", "s002", "s003"],
            )

    def test_changing_the_title_regenerates_prompts_but_not_the_base(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=3)
            transcript = Transcript("es", 9, [], "x")
            llm = CountingLLM()
            self._run(project, transcript, llm)
            calls = llm.batches

            project.video_title = "Un título nuevo"
            prompts.generate(project, transcript, llm)

            self.assertEqual(llm.batches, calls + 1)
            self.assertEqual(
                llm.payloads[-1].get("video_title"), "Un título nuevo"
            )


class CleanSceneTest(unittest.TestCase):
    def test_removes_ids_and_aspect(self) -> None:
        scene = prompts._clean_scene(
            "s007: a wide establishing shot of the place with soft light 16:9 horizontal"
        )
        self.assertNotIn("s007", scene)
        self.assertNotIn("16:9", scene)

    def test_short_or_empty_text_is_discarded(self) -> None:
        self.assertEqual(prompts._clean_scene("s001: a shot 16:9 horizontal"), "")
        self.assertEqual(prompts._clean_scene(""), "")

    def test_long_text_is_trimmed(self) -> None:
        long = " ".join(["word"] * 200)
        self.assertLessEqual(len(prompts._clean_scene(long).split()), 120)


class SeoFakeLLM:
    name = "openai"

    def __init__(self) -> None:
        self.payloads: list[dict] = []

    def json(self, system: str, user: str, image=None):
        self.payloads.append(json.loads(user))
        return {"title": "T", "description": "D", "keywords": "k"}

    def text(self, system: str, user: str, image=None) -> str:
        return ""


class SeoTest(unittest.TestCase):
    def test_seo_payload_carries_the_working_title(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            project.video_title = "Título de trabajo"
            llm = SeoFakeLLM()

            prompts.generate_seo(project, Transcript("es", 6, [], "x"), llm)

            self.assertEqual(llm.payloads[0].get("working_title"), "Título de trabajo")

    def test_keywords_never_exceed_limit(self) -> None:
        raw = ", ".join(f"palabra numero {index}" for index in range(200))
        result = prompts.enforce_keywords(raw)
        self.assertTrue(result)
        self.assertLessEqual(len(result), 500)

    def test_template_seo_has_all_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=2)
            transcript = Transcript(
                "es",
                6,
                [],
                "Un faro al amanecer. Las olas rompen con fuerza. El viento sopla con calma.",
            )
            template = type("Template", (), {"name": "template"})()
            seo = prompts.generate_seo(project, transcript, template)

            self.assertTrue(seo.title)
            self.assertTrue(seo.description)
            self.assertLessEqual(len(seo.keywords), 500)

    def test_extract_json_with_prose_and_fences(self) -> None:
        data = extract_json('Claro:\n```json\n{"a": 1}\n```\nEso es todo.')
        self.assertEqual(data, {"a": 1})


if __name__ == "__main__":
    unittest.main()
