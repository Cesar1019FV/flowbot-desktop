import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import runner
from errors import FlowServiceError, StopRequested
from plan import store
from plan.models import ImagePrompt, Project, Slot


def make_project(tmp: str, count: int) -> Project:
    slots = [
        Slot(f"s{index:03d}", index, index * 3.0, index * 3.0 + 3.0, 90, f"texto {index}")
        for index in range(1, count + 1)
    ]
    prompts = [ImagePrompt(slot.id, f"prompt {slot.index}", 0) for slot in slots]
    return Project(
        work_dir=Path(tmp),
        input_path=Path(tmp) / "a.mp3",
        slots=slots,
        prompts=prompts,
    )


class FlowBatchesTest(unittest.TestCase):
    def test_hundred_scenes_make_five_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batches = runner._flow_batches(make_project(tmp, 100))

        self.assertEqual([len(batch) for batch in batches], [20] * 5)

    def test_remainder_goes_to_the_last_batch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batches = runner._flow_batches(make_project(tmp, 103))

        self.assertEqual([len(batch) for batch in batches], [20] * 5 + [3])

    def test_three_hundred_scenes_make_fifteen_batches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batches = runner._flow_batches(make_project(tmp, 300))

        self.assertEqual(len(batches), 15)

    def test_existing_images_are_left_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 25)
            project.images_dir.mkdir(parents=True)
            (project.images_dir / "s001.png").write_bytes(b"png")

            batches = runner._flow_batches(project)

        self.assertEqual([len(batch) for batch in batches], [19, 5])
        self.assertEqual(batches[0][0].id, "s002")
        self.assertEqual(batches[1][0].id, "s021")


class ImagesFlowTest(unittest.TestCase):
    def test_sends_one_block_of_twenty_per_call_in_the_same_project(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 120)
            reference = work / "reference.png"
            reference.write_bytes(b"png")
            project.reference_image = reference
            store.save(project)
            events: list[dict] = []
            calls: list[tuple[str, list, bool, str]] = []
            references_seen: list = []

            def fake_generate(
                project_name,
                items,
                aspect,
                stop,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                calls.append((project_name, list(items), fresh_project, agent_model))
                references_seen.append(agent_references)
                if on_progress:
                    on_progress(100, "ok")
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.config.flow_mcp_agent_model", return_value="Nano Banana 2.1"), \
                patch("runner.service.ensure_ready") as ensure, \
                patch("runner.service.cancel_queued", return_value=0) as cancel, \
                patch("runner.service.agent_settings", return_value={"model": "🍌 Nano Banana 2.1"}) as settings, \
                patch(
                    "runner.service.upload_references",
                    side_effect=lambda _project, files: {
                        "results": [
                            {"name": f"fm-{name}.png"} for _path, name in files
                        ]
                    },
                ), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), events.append, threading.Event())

        self.assertEqual(len(calls), 6)
        self.assertTrue(all(len(items) == 20 for _project, items, _fresh, _model in calls))
        self.assertTrue(all(project == "TEST PROJECT" for project, _items, _fresh, _model in calls))
        self.assertTrue(all(fresh is False for _project, _items, fresh, _model in calls))
        self.assertTrue(all(model == "Nano Banana 2.1" for _project, _items, _fresh, model in calls))
        self.assertTrue(
            all(refs == [("asset:fm-host.png", "host")] for refs in references_seen)
        )
        ensure.assert_called_once()
        self.assertTrue(ensure.call_args.kwargs["fresh"])
        cancel.assert_called_once_with("TEST PROJECT")
        settings.assert_called_once_with("TEST PROJECT", "Nano Banana 2.1", "16:9")
        self.assertTrue(any(event.get("msg", "").startswith("Bloque 1/6") for event in events))
        self.assertTrue(any(event.get("msg", "").startswith("Bloque 6/6") for event in events))
        self.assertEqual(events[-1], {"type": "done", "msg": "120 imágenes procesadas."})

    def test_style_images_are_uploaded_once_and_reused_in_every_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 45)
            host = work / "reference.png"
            host.write_bytes(b"host")
            style1 = work / "uno.png"
            style1.write_bytes(b"uno")
            style2 = work / "dos.jpg"
            style2.write_bytes(b"dos")
            project.reference_image = host
            project.style_images = [style1, style2]
            store.save(project)
            seen: list = []
            upload_batches: list[list[str]] = []

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                seen.append(agent_references)
                return [target for _slot, _prompt, target in items]

            def fake_upload(_project, files):
                labels = [name for _path, name in files]
                upload_batches.append(labels)
                return {"results": [{"name": f"fm-{name}.png"} for name in labels]}

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch("runner.service.upload_references", side_effect=fake_upload), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(upload_batches, [["host", "ref-1", "ref-2"]])
        expected = [
            ("asset:fm-host.png", "host"),
            ("asset:fm-ref-1.png", "ref-1"),
            ("asset:fm-ref-2.png", "ref-2"),
        ]
        self.assertEqual(len(seen), 3)
        self.assertTrue(all(refs == expected for refs in seen))

    def test_without_character_only_reference_images_are_uploaded(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            project.use_character = False
            host = work / "reference.png"
            host.write_bytes(b"host")
            ref = work / "ref.png"
            ref.write_bytes(b"ref")
            project.reference_image = host
            project.style_images = [ref]
            store.save(project)
            upload_batches: list[list[str]] = []
            seen: list = []

            def fake_upload(_project, files):
                labels = [name for _path, name in files]
                upload_batches.append(labels)
                return {"results": [{"name": f"fm-{name}.png"} for name in labels]}

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                seen.append(agent_references)
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch("runner.service.upload_references", side_effect=fake_upload), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(upload_batches, [["ref-1"]])
        self.assertTrue(all(refs == [("asset:fm-ref-1.png", "ref-1")] for refs in seen))

    def test_ten_reference_images_are_uploaded_in_order(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            project.use_character = False
            refs = []
            for index in range(11):
                path = work / f"ref{index}.png"
                path.write_bytes(b"x")
                refs.append(path)
            project.style_images = refs
            store.save(project)
            upload_batches: list[list[str]] = []

            def fake_upload(_project, files):
                labels = [name for _path, name in files]
                upload_batches.append(labels)
                return {"results": [{"name": f"fm-{name}.png"} for name in labels]}

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch("runner.service.upload_references", side_effect=fake_upload), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(
            upload_batches,
            [[f"ref-{index}" for index in range(1, 11)]],
        )

    def test_references_are_uploaded_before_the_agent_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            host = work / "reference.png"
            host.write_bytes(b"host")
            project.reference_image = host
            store.save(project)
            events: list[str] = []

            def fake_upload(_project, files):
                labels = [name for _path, name in files]
                events.append("upload:" + ",".join(labels))
                return {"results": [{"name": f"fm-{name}.png"} for name in labels]}

            def fake_settings(*_args, **_kwargs):
                events.append("settings")
                return {"model": "x"}

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", side_effect=fake_settings), \
                patch("runner.service.upload_references", side_effect=fake_upload), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(events[:2], ["upload:host", "settings"])

    def test_reference_attach_failure_retries_with_host_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            host = work / "reference.png"
            host.write_bytes(b"host")
            first = work / "style1.png"
            first.write_bytes(b"1")
            second = work / "style2.png"
            second.write_bytes(b"2")
            project.reference_image = host
            project.style_images = [first, second]
            store.save(project)
            calls: list[list] = []

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                calls.append(list(agent_references or []))
                if len(calls) == 1:
                    raise FlowServiceError(
                        "Only 1 of 3 reference image(s) attached in the agent composer."
                    )
                return [target for _slot, _prompt, target in items]

            def fake_upload(_project, files):
                return {
                    "results": [
                        {"name": f"fm-{name}.png"} for _path, name in files
                    ]
                }

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch("runner.service.upload_references", side_effect=fake_upload), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        expected = [
            ("asset:fm-host.png", "host"),
            ("asset:fm-ref-1.png", "ref-1"),
            ("asset:fm-ref-2.png", "ref-2"),
        ]
        self.assertEqual(calls[0], expected)
        self.assertEqual(calls[1], [("asset:fm-host.png", "host")])

    def test_batch_upload_failure_falls_back_to_one_by_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            host = work / "reference.png"
            host.write_bytes(b"host")
            first = work / "style1.png"
            first.write_bytes(b"1")
            second = work / "style2.png"
            second.write_bytes(b"2")
            project.reference_image = host
            project.style_images = [first, second]
            store.save(project)
            uploaded: list[str] = []
            seen: list = []

            def fake_single(_project, _path, label):
                uploaded.append(label)
                return {"name": f"fm-{label}.png"}

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                seen.append(agent_references)
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch(
                    "runner.service.upload_references",
                    side_effect=FlowServiceError("upload_assets: Not found."),
                ), \
                patch("runner.service.upload_reference", side_effect=fake_single), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(uploaded, ["host", "ref-1", "ref-2"])
        self.assertEqual(
            seen[0],
            [
                ("asset:fm-host.png", "host"),
                ("asset:fm-ref-1.png", "ref-1"),
                ("asset:fm-ref-2.png", "ref-2"),
            ],
        )

    def test_partial_batch_upload_falls_back_only_for_failed_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            project = make_project(tmp, 20)
            project.use_character = False
            styles = []
            for index in range(2):
                path = work / f"style{index}.png"
                path.write_bytes(b"x")
                styles.append(path)
            project.style_images = styles
            store.save(project)
            seen: list = []

            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                seen.append(agent_references)
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "x"}), \
                patch(
                    "runner.service.upload_references",
                    return_value={
                        "results": [
                            {"name": "fm-ref-1.png"},
                            {"error": "Flow did not finish processing"},
                        ]
                    },
                ), \
                patch("runner.service.upload_reference") as single, \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                runner.images_flow(str(work), lambda _event: None, threading.Event())

        self.assertEqual(
            seen[0],
            [
                ("asset:fm-ref-1.png", "ref-1"),
                (str(styles[1]), "ref-2"),
            ],
        )
        single.assert_not_called()

    def test_stop_between_blocks_does_not_start_the_next_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            store.save(make_project(tmp, 45))
            stop = threading.Event()
            calls: list[int] = []
            def fake_generate(
                project_name,
                items,
                aspect,
                stop_event,
                log,
                on_progress=None,
                fresh_project=None,
                agent_model="",
                agent_references=None,
            ):
                calls.append(len(items))
                stop_event.set()
                return [target for _slot, _prompt, target in items]

            with patch("runner.service.project_title", return_value="TEST PROJECT"), \
                patch("runner.service.ensure_ready"), \
                patch("runner.service.cancel_queued", return_value=0), \
                patch("runner.service.agent_settings", return_value={"model": "Nano Banana 2.1"}), \
                patch("runner.flow_images.generate", side_effect=fake_generate):
                with self.assertRaises(StopRequested):
                    runner.images_flow(str(work), lambda _event: None, stop)

        self.assertEqual(calls, [20])


class CacheKeyTest(unittest.TestCase):
    def test_cache_key_includes_the_alignment_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = make_project(tmp, 1)
            project.input_path.write_bytes(b"x")
            with patch("runner.word_align.cache_suffix", return_value="whisperx-v1"):
                key = runner._cache_key(project)

        self.assertTrue(key.endswith("|whisperx-v1"))


if __name__ == "__main__":
    unittest.main()
