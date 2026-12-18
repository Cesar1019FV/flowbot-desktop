import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import config
from errors import FlowServiceError
from flow import images, service


class SceneTest(unittest.TestCase):
    def test_scene_is_a_free_image(self) -> None:
        scene = service.scene("a red fox", "16:9")
        self.assertEqual(scene["type"], "image")
        self.assertEqual(scene["aspect_ratio"], "16:9")
        self.assertEqual(scene["max_credits"], 0)
        self.assertEqual(scene["variants"], 1)
        self.assertNotIn("model", scene)

    def test_scene_can_pin_a_model(self) -> None:
        scene = service.scene("a red fox", "9:16", "Nano Banana Pro")
        self.assertEqual(scene["model"], "Nano Banana Pro")


class ProjectTitleTest(unittest.TestCase):
    def test_title_carries_the_base_and_a_timestamp(self) -> None:
        title = service.project_title("FlowBotPrueba")
        self.assertTrue(title.startswith("FlowBotPrueba "))
        self.assertRegex(title, r"^\S.* \d{4}-\d{2}-\d{2} \d{2}\.\d{2}\.\d{2}$")

    def test_empty_base_falls_back(self) -> None:
        self.assertTrue(service.project_title("   ").startswith("FlowBot "))


class EnsureReadyTest(unittest.TestCase):
    OPEN = {"signedIn": True, "inProject": True, "url": "https://flow.google.com/project/old"}

    def test_reuses_the_open_project_by_default(self) -> None:
        with mock.patch.object(service, "status", return_value={"flow": dict(self.OPEN)}), mock.patch.object(
            service, "new_project"
        ) as created:
            ready = service.ensure_ready("FlowBotPrueba")
        created.assert_not_called()
        self.assertEqual(ready["url"], self.OPEN["url"])

    def test_fresh_creates_a_project_even_when_one_is_open(self) -> None:
        made: list[str] = []
        new = {"signedIn": True, "inProject": True, "url": "https://flow.google.com/project/new"}
        with mock.patch.object(service, "status", side_effect=[{"flow": dict(self.OPEN)}, {"flow": new}]), mock.patch.object(
            service, "new_project", side_effect=lambda title: made.append(title) or {"url": new["url"]}
        ):
            ready = service.ensure_ready("FlowBotPrueba 2026", fresh=True)
        self.assertEqual(made, ["FlowBotPrueba 2026"])
        self.assertEqual(ready["url"], new["url"])


class CancelTest(unittest.TestCase):
    def test_cancel_refuses_a_job_that_is_already_running(self) -> None:
        with mock.patch.object(service, "_post", return_value={"id": "abc12345", "status": "running"}):
            with self.assertRaises(FlowServiceError) as caught:
                service.cancel("abc12345")
        self.assertIn("flow-mcp", caught.exception.user_message)

    def test_cancel_accepts_a_queued_job(self) -> None:
        with mock.patch.object(service, "_post", return_value={"id": "abc12345", "status": "cancelled"}):
            job = service.cancel("abc12345")
        self.assertEqual(job["status"], "cancelled")


class AgentEndpointTest(unittest.TestCase):
    def test_agent_sends_the_whole_script_in_one_call(self) -> None:
        with mock.patch.object(service, "ensure_server"), mock.patch.object(
            service, "_post", return_value={"jobs": []}
        ) as post:
            service.agent("FlowBotPrueba", ["one", "two"], "9:16")
        method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(method, "agent")
        self.assertEqual(payload["scenes"], ["one", "two"])
        self.assertEqual(payload["aspect_ratio"], "9:16")
        self.assertEqual(payload["download_quality"], "original")
        self.assertNotIn("model", payload)

    def test_agent_can_pick_a_model(self) -> None:
        with mock.patch.object(service, "_post", return_value={"jobs": []}) as post:
            service.agent("FlowBotPrueba", ["one"], "16:9", model="Nano Banana 2.1")
        _method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(payload["model"], "Nano Banana 2.1")

    def test_agent_attaches_references_to_every_scene(self) -> None:
        reference = Path("reference.png")
        with mock.patch.object(service, "ensure_server"), mock.patch.object(
            service, "_post", return_value={"jobs": []}
        ) as post:
            service.agent(
                "FlowBotPrueba",
                ["one", "two"],
                "16:9",
                references=[(reference, "host")],
            )
        _method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(
            payload["references"], [{"image": str(reference), "name": "host"}]
        )
        self.assertEqual(payload["scene_references"], [["host"], ["host"]])

    def test_agent_does_not_tag_every_scene_when_style_examples_are_attached(self) -> None:
        with mock.patch.object(service, "ensure_server"), mock.patch.object(
            service, "_post", return_value={"jobs": []}
        ) as post:
            service.agent(
                "FlowBotPrueba",
                ["one", "two"],
                "16:9",
                references=[
                    ("asset:host.png", "host"),
                    ("asset:style-1.png", "style-1"),
                ],
            )
        _method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(
            payload["references"],
            [
                {"image": "asset:host.png", "name": "host"},
                {"image": "asset:style-1.png", "name": "style-1"},
            ],
        )
        self.assertNotIn("scene_references", payload)

    def test_agent_settings_applies_the_model_without_scenes(self) -> None:
        with mock.patch.object(
            service, "_post", return_value={"model": "Nano Banana 2.1"}
        ) as post:
            result = service.agent_settings("FlowBotPrueba", "Nano Banana 2.1", "16:9")
        method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(method, "agent_settings")
        self.assertEqual(
            payload,
            {
                "project": "FlowBotPrueba",
                "model": "Nano Banana 2.1",
                "aspect_ratio": "16:9",
            },
        )
        self.assertEqual(result["model"], "Nano Banana 2.1")

    def test_upload_reference_sends_the_file_without_scenes(self) -> None:
        reference = Path("reference.png")
        with mock.patch.object(service, "ensure_server"), mock.patch.object(
            service, "_post", return_value={"name": "fm-upload.png"}
        ) as post:
            result = service.upload_reference("FlowBotPrueba", reference, "host")
        method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(method, "upload_asset")
        self.assertEqual(
            payload, {"file": str(reference), "label": "host"}
        )
        self.assertEqual(result["name"], "fm-upload.png")

    def test_upload_references_sends_all_files_in_one_call(self) -> None:
        first = Path("reference.png")
        second = Path("style.png")
        with mock.patch.object(service, "ensure_server"), mock.patch.object(
            service, "_post", return_value={"results": [{"name": "a"}, {"name": "b"}]}
        ) as post:
            result = service.upload_references(
                "FlowBotPrueba", [(first, "host"), (second, "ref-1")]
            )
        method, payload = post.call_args.args[0], post.call_args.args[1]
        self.assertEqual(method, "upload_assets")
        self.assertEqual(
            payload,
            {
                "files": [
                    {"file": str(first), "label": "host"},
                    {"file": str(second), "label": "ref-1"},
                ]
            },
        )
        self.assertEqual(result["results"], [{"name": "a"}, {"name": "b"}])


class GenerateTest(unittest.TestCase):
    def _run(self, **kwargs):
        asked: list[tuple[str, bool]] = []
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "s001.png"
            with mock.patch.object(service, "ensure_server"), mock.patch.object(
                service, "ensure_ready", side_effect=lambda title, log=None, fresh=False: asked.append((title, fresh))
            ), mock.patch.object(images, "_run_agent", return_value=([], [])) as agent, mock.patch.object(
                images, "_run_batch", return_value=([], [])
            ) as classic:
                images.generate("FlowBotPrueba", [("s001", "prompt", target)], "16:9", threading.Event(), **kwargs)
        return asked, agent, classic

    def test_generate_uses_a_project_of_its_own(self) -> None:
        asked, agent, classic = self._run()
        self.assertEqual(len(asked), 1)
        title, fresh = asked[0]
        self.assertTrue(fresh)
        self.assertTrue(title.startswith("FlowBotPrueba "))
        agent.assert_called_once()
        classic.assert_not_called()

    def test_generate_can_reuse_the_open_project(self) -> None:
        asked, _agent, _classic = self._run(fresh_project=False)
        self.assertEqual(asked, [("FlowBotPrueba", False)])

    def test_generate_falls_back_to_one_image_per_scene_when_asked(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_AGENT_ONLY": "0"}):
            _asked, agent, classic = self._run()
        agent.assert_not_called()
        classic.assert_called_once()

    def test_generate_passes_the_reference_to_each_agent_batch(self) -> None:
        reference = Path("reference.png")
        _asked, agent, _classic = self._run(
            agent_references=[(reference, "host")]
        )
        agent.assert_called_once()
        self.assertEqual(agent.call_args.args[-1], [(reference, "host")])


class AgentBatchTest(unittest.TestCase):
    def test_each_slot_takes_its_own_scene_number(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            out.mkdir()
            (out / "scene-01.png").write_bytes(b"one")
            (out / "scene-02.jpeg").write_bytes(b"two")
            first = Path(tmp) / "s001.png"
            second = Path(tmp) / "s002.png"
            done = {
                "finished": True,
                "jobs": [
                    {
                        "id": "j1",
                        "status": "done",
                        "files": [str(out / "scene-01.png"), str(out / "scene-02.jpeg")],
                    }
                ],
            }
            with mock.patch.object(
                service, "agent", return_value={"output_dir": str(out), "jobs": [{"id": "j1", "scene": "scene-01"}]}
            ), mock.patch.object(images, "_wait_all", return_value=done):
                saved, errors = images._run_agent(
                    "FlowBotPrueba",
                    [("s001", "prompt one", first), ("s002", "prompt two", second)],
                    "16:9",
                    threading.Event(),
                    lambda _message: None,
                    None,
                    0,
                    2,
                )
            self.assertEqual(errors, [])
            self.assertEqual([path.name for path in saved], ["s001.png", "s002.png"])
            self.assertEqual(first.read_bytes(), b"one")
            self.assertEqual(second.read_bytes(), b"two")

    def test_a_scene_the_agent_dropped_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            out.mkdir()
            (out / "scene-01.png").write_bytes(b"one")
            target = Path(tmp) / "s002.png"
            done = {
                "finished": True,
                "jobs": [{"id": "j1", "status": "done", "files": [str(out / "scene-01.png")]}],
            }
            with mock.patch.object(
                service, "agent", return_value={"output_dir": str(out), "jobs": [{"id": "j1", "scene": "scene-01"}]}
            ), mock.patch.object(images, "_wait_all", return_value=done):
                saved, errors = images._run_agent(
                    "FlowBotPrueba",
                    [("s001", "prompt one", Path(tmp) / "s001.png"), ("s002", "prompt two", target)],
                    "16:9",
                    threading.Event(),
                    lambda _message: None,
                    None,
                    0,
                    2,
                )
            self.assertEqual([path.name for path in saved], ["s001.png"])
            self.assertEqual(len(errors), 1)
            self.assertIn("s002", errors[0])


class WaitProgressTest(unittest.TestCase):
    def test_progress_counts_downloaded_files(self) -> None:
        seen: list[tuple[float, str]] = []
        state = {
            "finished": True,
            "jobs": [{"status": "running", "files": ["a.png", "b.png"]}],
        }
        with mock.patch.object(service, "wait", return_value=state):
            images._wait_all(
                ["j1"],
                threading.Event(),
                lambda _message: None,
                lambda pct, label: seen.append((pct, label)),
                0,
                4,
            )

        self.assertEqual(seen, [(50.0, "Imagen 2/4")])


class SceneFileTest(unittest.TestCase):
    def test_scene_number_reads_the_stem(self) -> None:
        self.assertEqual(images._scene_number("scene-07"), 7)
        self.assertEqual(images._scene_number(""), 1)

    def test_scene_files_ignores_other_names(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "scene-01.png"
            second = Path(tmp) / "scene-03-v2.jpeg"
            first.write_bytes(b"one")
            second.write_bytes(b"three")
            found = images._scene_files(["scene-02.png", str(first), str(second)])
        self.assertEqual(sorted(found), [1, 3])
        self.assertEqual(found[3].name, "scene-03-v2.jpeg")

    def test_numbered_file_falls_back_to_the_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene-04.png"
            path.write_bytes(b"four")
            self.assertEqual(images._numbered_file(tmp, 4), path)
            self.assertIsNone(images._numbered_file(tmp, 9))
            self.assertIsNone(images._numbered_file("", 4))


class SourceFileTest(unittest.TestCase):
    def test_uses_the_file_reported_by_flow(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene-01.png"
            path.write_bytes(b"image")
            found = images._source_file({"files": [str(path)]}, "")
            self.assertEqual(found, path)

    def test_falls_back_to_scene_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "scene-01.png"
            path.write_bytes(b"image")
            found = images._source_file({"scene": "scene-01"}, tmp)
            self.assertEqual(found, path)

    def test_missing_file_returns_none(self) -> None:
        self.assertIsNone(images._source_file({}, ""))


class ConfigTest(unittest.TestCase):
    def test_flow_mcp_dir_reads_env(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_DIR": r"C:\tmp\flow-mcp"}):
            self.assertEqual(config.flow_mcp_dir(), Path(r"C:\tmp\flow-mcp"))

    def test_flow_mcp_port_reads_env(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_PORT": "9333"}):
            self.assertEqual(config.flow_mcp_port(), 9333)

    def test_fresh_flow_project_is_the_default(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != "FLOW_MCP_FRESH_PROJECT"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(config.flow_mcp_fresh_project())

    def test_fresh_flow_project_can_be_turned_off(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_FRESH_PROJECT": "0"}):
            self.assertFalse(config.flow_mcp_fresh_project())

    def test_images_use_the_agent_by_default(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != "FLOW_MCP_AGENT_ONLY"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertTrue(config.flow_mcp_agent_only())

    def test_the_agent_can_be_turned_off(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_AGENT_ONLY": "0"}):
            self.assertFalse(config.flow_mcp_agent_only())

    def test_agent_model_reads_env(self) -> None:
        with mock.patch.dict(os.environ, {"FLOW_MCP_AGENT_MODEL": "Nano Banana 2.1"}):
            self.assertEqual(config.flow_mcp_agent_model(), "Nano Banana 2.1")

    def test_agent_model_defaults_to_banana_21(self) -> None:
        env = {key: value for key, value in os.environ.items() if key != "FLOW_MCP_AGENT_MODEL"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(config.flow_mcp_agent_model(), "Nano Banana 2.1")


if __name__ == "__main__":
    unittest.main()
