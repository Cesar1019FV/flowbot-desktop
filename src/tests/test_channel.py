import json
import tempfile
import unittest
from pathlib import Path

import config
from plan import beats, blocks, channel, prompts, store
from plan.models import ImagePrompt, Project, Seo, Slot, Transcript, Word


BRIEF = "Canal de historia: tono épico, público joven, colores oscuros y dorados."


class RecordingLLM:
    name = "openai"

    def __init__(self) -> None:
        self.systems: list[str] = []
        self.payloads: list[dict] = []

    def json(self, system: str, user: str, image=None):
        self.systems.append(system)
        payload = json.loads(user)
        self.payloads.append(payload)
        if "visual bible" in system:
            return {"style": "dark epic look"}
        if "visual base pattern" in system or "style paragraph" in system:
            return {"base_pattern": "REFERENCE DESCRIPTION"}
        if "beats" in payload:
            words = payload["words"]
            return {
                "beats": [
                    {"from": words[0]["i"], "to": words[-1]["i"], "kind": "scene"}
                ]
            }
        if "prompts" in payload or "slots" in payload:
            return {
                "prompts": [
                    {"slot_id": slot["slot_id"], "prompt": "Shot of the scene " + "with a clear gesture and simple background" * 2}
                    for slot in payload["slots"]
                ]
            }
        return {"title": "T", "description": "D", "keywords": "k"}

    def text(self, system: str, user: str, image=None) -> str:
        return ""


def make_project(tmp: str, count: int = 2) -> Project:
    slots = [
        Slot(f"s{i:03d}", i, i * 3.0, i * 3.0 + 3.0, 90, f"texto {i}")
        for i in range(1, count + 1)
    ]
    return Project(
        work_dir=Path(tmp),
        input_path=Path(tmp) / "a.mp3",
        slots=slots,
        prompts=[ImagePrompt(slot.id, f"prompt {slot.index}") for slot in slots],
        channel_prompt=BRIEF,
    )


class ChannelHelpersTest(unittest.TestCase):
    def test_normalise_collapses_spaces_and_caps_length(self) -> None:
        self.assertEqual(channel.normalise("  a\n b   c "), "a b c")
        long = "x" * (config.MAX_CHANNEL_CHARS + 100)
        self.assertEqual(len(channel.normalise(long)), config.MAX_CHANNEL_CHARS)

    def test_empty_brief_leaves_the_system_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            project.channel_prompt = "   "
            self.assertEqual(
                channel.with_brief(prompts.PROMPTS_SYSTEM, project), prompts.PROMPTS_SYSTEM
            )

    def test_with_brief_inserts_before_json_and_sets_precedence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            text = channel.with_brief(prompts.PROMPTS_SYSTEM, project)
            self.assertIn("CHANNEL BRIEF", text)
            self.assertIn(BRIEF, text)
            self.assertIn("the rules above always win", text)
            self.assertLess(text.index(BRIEF), text.index("Return only JSON:"))
            self.assertIn("Return only JSON:", text)

    def test_spanish_marker_is_used_for_spanish_system(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            text = channel.with_brief(beats.BEATS_SYSTEM, project, lang="es")
            self.assertIn("BRIEF DEL CANAL", text)
            self.assertIn(BRIEF, text)
            self.assertLess(text.index(BRIEF), text.index("Devuelve SOLO JSON:"))
            self.assertIn("Devuelve SOLO JSON:", text)


class ChannelInjectionTest(unittest.TestCase):
    def test_beats_system_receives_the_brief(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            transcript = Transcript(
                "es", 3.0, [Word(0.0, 1.0, "hola")], "hola", cache_key="k"
            )
            llm = RecordingLLM()

            beats.propose(project, transcript, llm)

            self.assertTrue(llm.systems)
            self.assertIn(BRIEF, llm.systems[0])
            self.assertIn("mandan las reglas anteriores", llm.systems[0])

    def test_prompts_base_and_batches_receive_the_brief(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            transcript = Transcript("es", 6.0, [], "la historia", cache_key="k")
            llm = RecordingLLM()

            prompts.generate(project, transcript, llm)

            self.assertGreaterEqual(len(llm.systems), 2)
            self.assertTrue(all(BRIEF in system for system in llm.systems))

    def test_seo_system_receives_the_brief(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            llm = RecordingLLM()

            prompts.generate_seo(project, Transcript("es", 6.0, [], "historia"), llm)

            self.assertIn(BRIEF, llm.systems[0])
            self.assertIn("Devuelve SOLO JSON:", llm.systems[0])

    def test_changing_the_brief_changes_base_key_and_fingerprints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            transcript = Transcript("es", 6.0, [], "x", cache_key="k")
            project.channel_prompt = ""
            base_key_empty = prompts._base_key(project, transcript)
            fingerprint_empty = prompts._fingerprint(
                project.slots[0], 0, project.slots, "base", "16:9", "", ""
            )
            project.channel_prompt = BRIEF
            base_key_brief = prompts._base_key(project, transcript)
            fingerprint_brief = prompts._fingerprint(
                project.slots[0], 0, project.slots, "base", "16:9", "", BRIEF
            )

            self.assertNotEqual(base_key_empty, base_key_brief)
            self.assertNotEqual(fingerprint_empty, fingerprint_brief)

    def test_blocks_header_carries_the_brief_and_keeps_twenty_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, count=45)
            project.prompts = [
                ImagePrompt(slot.id, f"descripción {slot.index}") for slot in project.slots
            ]
            result = blocks.build_blocks(project)

            header, lines = result[0].text.split("\n\n", 1)
            self.assertIn(BRIEF, header)
            self.assertIn("never render this brief as text in the images", header)
            self.assertEqual(len([line for line in lines.splitlines() if line.strip()]), 20)
            self.assertTrue(lines.startswith("s001:"))
            self.assertEqual(result[-1].size, 5)


class ChannelStoreTest(unittest.TestCase):
    def test_project_round_trips_the_channel_prompt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            store.save(project)

            loaded = store.load(Path(tmp))

            self.assertEqual(loaded.channel_prompt, BRIEF)

    def test_set_channel_prompt_invalidates_outputs_and_clears_seo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            project.base_pattern = "base"
            project.base_key = "key"
            project.seo = Seo("T", "D", "k")

            changed = store.set_channel_prompt(project, "  otro   canal ")

            self.assertTrue(changed)
            self.assertEqual(project.channel_prompt, "otro canal")
            self.assertEqual(project.base_pattern, "")
            self.assertEqual(project.base_key, "")
            self.assertEqual(project.prompts, [])
            self.assertEqual(project.seo.title, "")
            self.assertEqual(project.seo.description, "")
            self.assertEqual(project.seo.keywords, "")

    def test_same_channel_prompt_does_not_invalidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp)
            project.base_pattern = "base"
            project.seo = Seo("T", "D", "k")

            changed = store.set_channel_prompt(project, BRIEF)

            self.assertFalse(changed)
            self.assertEqual(project.base_pattern, "base")
            self.assertEqual(project.seo.title, "T")


if __name__ == "__main__":
    unittest.main()
