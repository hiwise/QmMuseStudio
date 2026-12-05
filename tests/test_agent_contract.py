import contextlib
import io
import json
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import requests
from pydantic import ValidationError

from tools import lint_agent_contract, muse_canvas, muse_project, muse_studio


class AgentContractTests(unittest.TestCase):
    def test_bilingual_readme_rejects_regressions(self):
        for name in lint_agent_contract.SECTIONS:
            source = (lint_agent_contract.ROOT / name).read_text(encoding="utf-8")
            self.assertEqual(lint_agent_contract.readme_problems(name, source), [])
            for mutated in (
                source + "\n## COOL AI\n",
                source.replace("https://x.com/hiwise_aigc", "https://x.com/other"),
                source.replace("git clone ", "git fetch "),
                source.replace("CC BY 4.0", "MIT"),
            ):
                with self.subTest(name=name, mutated=mutated[-60:]):
                    self.assertTrue(lint_agent_contract.readme_problems(name, mutated))

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.project = self.root / "production"
        self.project.mkdir()
        self.image = self.project / "legacy.png"
        self.image.write_bytes(b"fixture")
        self.manifest = {
            "anchors": [],
            "shots": [{"id": "shot1", "final_prompt": "A close-up."}],
        }
        self.save_manifest()

    def save_manifest(self):
        (self.project / "project.json").write_text(json.dumps(self.manifest), encoding="utf-8")

    def studio(self, *argv):
        error = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(error):
            code = muse_studio.main(list(argv))
        return code, error.getvalue()

    def test_video_commands_need_the_confirmation_flag_before_network(self):
        for args in (("video", "--prompt", "A close-up."), ("project", "video", str(self.project))):
            with self.subTest(args=args), patch.object(muse_studio, "request_json") as request:
                code, error = self.studio(*args)
                self.assertEqual(code, 2)
                self.assertIn("--confirm-submit", error)
                request.assert_not_called()
                self.assertEqual(self.studio(*args, "--dry-run")[0], 0)
                request.assert_not_called()

    def test_submission_timeout_posts_once_and_reports_uncertainty(self):
        with (patch.object(muse_studio, "api_key", return_value="fixture-only"),
              patch.object(muse_studio.requests, "request", side_effect=requests.Timeout) as request):
            code, error = self.studio("video", "--prompt", "A close-up.", "--confirm-submit")
        self.assertEqual(code, 1)
        self.assertIn("勿重新提交", error)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.args[0], "POST")

    def test_polling_failure_reports_existing_task_id_without_resubmitting(self):
        posted = Mock(ok=True, status_code=200)
        posted.json.return_value = {"id": "prior-task"}
        with (patch.object(muse_studio, "api_key", return_value="fixture-only"),
              patch.object(muse_studio, "save_task_record", return_value=self.root / "prior-task.json"),
              patch.object(muse_studio.requests, "request", side_effect=[posted, requests.Timeout]) as request):
            code, error = self.studio("video", "--prompt", "A close-up.", "--confirm-submit", "--wait")
        self.assertEqual(code, 1)
        self.assertIn("prior-task", error)
        self.assertEqual([call.args[0] for call in request.call_args_list], ["POST", "GET"])

    def test_provenance_gate_and_idempotent_quarantine(self):
        self.manifest["anchors"] = [
            {"file": "legacy.png", "kind": "image", "source": {"tool": "image_gen.imagegen"}},
            {"file": "unknown.png", "kind": "image"},
            {"file": "external.png", "kind": "image", "source": {"tool": "other"}},
            {"file": "valid.png", "kind": "image", "source": {"tool": "muse-image"}},
            {"file": "brief.pdf", "kind": "document"},
        ]
        self.manifest["shots"][0]["refs"] = [
            {"file": "alternate.png", "source": {"tool": "IMAGE_GEN"}},
            {"file": "user-reference.png", "source": {"type": "local"}},
        ]
        self.save_manifest()
        with (patch.object(muse_studio, "submit_video_task") as submit,
              patch.object(muse_canvas, "canvas_health") as canvas):
            error = self.studio("project", "video", str(self.project), "--dry-run")
            self.assertEqual(error[0], 2)
            self.assertIn("project quarantine", error[1])
            self.assertEqual(muse_canvas.main(["import", "--project", str(self.project), "--dry-run"]), 2)
            submit.assert_not_called()
            canvas.assert_not_called()
        self.assertEqual(self.studio("project", "quarantine", str(self.project))[0], 0)
        data = muse_project.load_manifest(self.project)
        self.assertEqual(len(data["quarantined_refs"]), 4)
        self.assertEqual([ref["file"] for ref in data["anchors"]], ["valid.png", "brief.pdf"])
        self.assertEqual(data["shots"][0]["refs"][0]["file"], "user-reference.png")
        self.assertEqual(self.image.read_bytes(), b"fixture")
        before = (self.project / "project.json").read_bytes()
        self.assertEqual(self.studio("project", "quarantine", str(self.project))[0], 0)
        self.assertEqual((self.project / "project.json").read_bytes(), before)

    def test_local_images_can_be_shot_refs_but_do_not_get_muse_provenance(self):
        args = ("project", "add-ref", str(self.project), "--file", str(self.image))
        self.assertEqual(self.studio(*args, "--anchor")[0], 2)
        self.assertFalse((self.project / "refs").exists())
        self.assertEqual(self.studio(*args)[0], 0)
        [reference] = muse_project.load_manifest(self.project)["shots"][0]["refs"]
        self.assertEqual(reference["source"]["type"], "local")
        self.assertNotIn("tool", reference["source"])

    def test_export_with_closed_canvas_does_not_silently_read_snapshot(self):
        with (patch.object(muse_canvas, "canvas_health", return_value={"ok": True, "hasCanvas": False}),
              patch.object(muse_canvas, "offline_snapshot") as offline):
            self.assertEqual(muse_canvas.main(["export", "--out", str(self.project)]), 2)
            offline.assert_not_called()

    def test_export_cannot_target_canvas_store(self):
        canvas_data = self.root / "canvas-data"
        target = canvas_data / "project"
        snapshot = muse_canvas.Snapshot(project_id="fixture", title="Fixture", connections=[], selected_ids=set(), nodes=[
            muse_canvas.Node(id="s", type="group", title="Shot 1"),
        ])
        with patch.object(muse_canvas, "live_snapshot", return_value=snapshot):
            result = muse_canvas.main(["--data-dir", str(canvas_data), "export", "--out", str(target)])
        self.assertEqual(result, 2)
        self.assertFalse(canvas_data.exists())

    def test_video_api_requires_explicit_submission_confirmation(self):
        import app

        with self.assertRaises(ValidationError):
            app.VideoRequest(prompt="A close-up.")
        for value in (False, 1, "true", None):
            with self.subTest(value=value), self.assertRaises(ValidationError):
                app.VideoRequest(prompt="A close-up.", confirm_submit=value)
        request = app.VideoRequest(prompt="A close-up.", confirm_submit=True)
        self.assertTrue(request.confirm_submit)

    def test_video_api_rejects_unconfirmed_request_before_creating_task(self):
        import app

        request = app.VideoRequest.model_construct(prompt="A close-up.", confirm_submit=False)
        with (patch.object(app.store, "create_task") as create_task,
              patch.object(app, "_run_generation") as run_generation):
            with self.assertRaises(app.HTTPException) as raised:
                asyncio.run(app.create_video(request))
        self.assertEqual(raised.exception.status_code, 400)
        create_task.assert_not_called()
        run_generation.assert_not_called()

    def test_video_generation_never_hedges_or_resubmits(self):
        import app

        calls = []
        account = app.store.add_account({"hatch_sess": "single-video"}, "single-video")
        self.addCleanup(app.store.delete_account, account["id"])

        def generate(*args, **kwargs):
            calls.append(kwargs.get("account_id"))
            raise app.MuseSubmissionUnknownError("任务状态未知")

        with (patch.object(app, "_renew_and_persist", return_value=None),
              patch.object(app, "_sync_cookies"),
              patch.object(app.store, "mark"),
              patch.object(app.engine, "start"),
              patch.object(app.engine, "reset_thread"),
              patch.object(app.engine, "close_current_page"),
              patch.object(app.engine, "generate", side_effect=generate)):
            with self.assertRaises(app.MuseSubmissionUnknownError):
                app._run_generation("A close-up.", "video", 30)
        self.assertEqual(len(calls), 1)

    def test_video_generation_reports_post_send_failure_without_retrying(self):
        import app

        calls = []
        account = app.store.add_account({"hatch_sess": "single-video-timeout"}, "single-video-timeout")
        self.addCleanup(app.store.delete_account, account["id"])

        def generate(*args, **kwargs):
            calls.append(1)
            raise app.MuseGenerationError("等待生成超时，未出现新的生成结果")

        with (patch.object(app, "_renew_and_persist", return_value=None),
              patch.object(app, "_sync_cookies"),
              patch.object(app.store, "mark"),
              patch.object(app.engine, "start"),
              patch.object(app.engine, "reset_thread"),
              patch.object(app.engine, "close_current_page"),
              patch.object(app.engine, "generate", side_effect=generate)):
            with self.assertRaises(app.MuseGenerationError):
                app._run_generation("A close-up.", "video", 30)
        self.assertEqual(calls, [1])

    def test_video_task_keeps_unknown_submission_state(self):
        import app

        with (patch.object(app.store, "create_task", return_value={
                  "id": "task-unknown", "created_at": 1, "status": "queued"}),
              patch.object(app.store, "update_task") as update_task,
              patch.object(app, "_prepare_reference_images", return_value=[]),
              patch.object(app, "_run_generation",
                           side_effect=app.MuseSubmissionUnknownError("任务状态未知"))):
            result = asyncio.run(app.create_video(
                app.VideoRequest(prompt="A close-up.", confirm_submit=True)))
        deadline = time.monotonic() + 2
        statuses = []
        while time.monotonic() < deadline:
            statuses = [call.kwargs.get("status") for call in update_task.call_args_list]
            if "unknown" in statuses or "failed" in statuses:
                break
            time.sleep(0.01)
        self.assertEqual(result["task_id"], "task-unknown")
        self.assertIn("unknown", statuses)
        self.assertNotIn("failed", statuses)

    def test_cli_stops_polling_an_unknown_video_task(self):
        response = Mock(ok=True, status_code=200)
        response.json.return_value = {
            "id": "task-unknown",
            "status": "unknown",
            "error": "提交状态未知，禁止重提",
        }
        with (patch.object(muse_studio, "request_json", return_value=response.json()) as request,
              patch.object(muse_studio.time, "sleep", side_effect=AssertionError("unexpected poll")) as sleep):
            code = muse_studio.wait_for_task(
                "http://127.0.0.1:1",
                "task-unknown",
                timeout=900,
                poll_interval=5,
                download=False,
                out_dir=self.root,
                json_mode=True,
            )
        self.assertEqual(code, 1)
        self.assertEqual(request.call_count, 1)
        sleep.assert_not_called()

    def test_studio_requires_confirmation_before_video_post(self):
        source = (Path(__file__).resolve().parents[1] / "studio.js").read_text(encoding="utf-8")
        confirmation = source.index("confirmSubmit")
        submission = source.index('api("/v1/videos"')
        self.assertLess(confirmation, submission)
        self.assertIn("confirm_submit: true", source)

    def test_video_browser_send_stops_after_ambiguous_click(self):
        from engine import MuseEngine

        engine = object.__new__(MuseEngine)
        engine.page = Mock()
        engine.page.js.side_effect = [None, '{"x":10,"y":10}', 10]
        with (patch.object(engine, "_click_send", side_effect=["disabled", "error", "clicked"]) as click,
              patch("engine.time.sleep")):
            self.assertEqual(engine._send("A close-up.", single_submit=True), "error")
        self.assertEqual(click.call_count, 2)
        self.assertEqual(
            [call.args[0] for call in engine.page.send.call_args_list],
            ["Input.dispatchMouseEvent", "Input.dispatchMouseEvent"],
        )


if __name__ == "__main__":
    unittest.main()

