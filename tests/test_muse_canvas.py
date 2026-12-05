import base64
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import muse_canvas, muse_project, muse_studio


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

def image_node(node_id, title, x, y, group_id, key):
    return {
        "id": node_id,
        "type": "image",
        "title": title,
        "position": {"x": x, "y": y},
        "width": 320,
        "height": 240,
        "metadata": {
            "groupId": group_id,
            "status": "success",
            "images": [{
                "id": f"{node_id}-image",
                "status": "success",
                "content": "",
                "storageKey": key,
                "naturalWidth": 1024,
                "naturalHeight": 1024,
                "bytes": len(PNG_BYTES),
                "mimeType": "image/png",
            }],
            "primaryImageId": f"{node_id}-image",
        },
    }


def text_node(node_id, title, content, x, y, group_id=""):
    return {
        "id": node_id,
        "type": "text",
        "title": title,
        "position": {"x": x, "y": y},
        "width": 320,
        "height": 160,
        "metadata": {"content": content, "groupId": group_id},
    }


def group_node(node_id, title, x, y):
    return {
        "id": node_id,
        "type": "group",
        "title": title,
        "position": {"x": x, "y": y},
        "width": 900,
        "height": 500,
        "metadata": {},
    }


class MuseCanvasTests(unittest.TestCase):
    def test_push_source_tracks_registered_file_without_borrowing_task_id(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        target = root / "image.png"
        shot = {"last_task_id": "unrelated"}
        candidate = {"file": target.name, "source": {"tool": "muse-image", "task_id": "image-1"}}
        manifest = {"anchors": [candidate], "shots": [shot]}
        self.assertEqual(muse_canvas.push_source(root, manifest, shot, target, "image"),
                         candidate["source"])
        candidate["source"] = {"type": "local"}
        self.assertEqual(muse_canvas.push_source(root, manifest, shot, target, "image"),
                         {"type": "local"})
        candidate["source"] = {"tool": "image_gen"}
        with self.assertRaises(muse_canvas.CanvasError):
            muse_canvas.push_source(root, manifest, shot, target, "image")
        manifest["anchors"] = []
        with self.assertRaises(muse_canvas.CanvasError):
            muse_canvas.push_source(root, manifest, shot, target, "image")
        video = root / "video.mp4"
        shot["outputs"] = [{"path": str(video), "status": "completed", "task_id": "video-1"}]
        self.assertEqual(muse_canvas.push_source(root, manifest, shot, video, "video"),
                         {"tool": "muse-video", "task_id": "video-1"})

    def test_export_falls_back_offline_only_when_requested(self):
        parser = muse_canvas.build_parser()
        self.assertFalse(parser.parse_args(["export"]).fallback_offline)
        self.assertTrue(parser.parse_args(["export", "--fallback-offline"]).fallback_offline)
        self.assertFalse(parser.parse_args(["export", "--no-fallback-offline"]).fallback_offline)

    def test_role_inference(self):
        self.assertEqual(muse_canvas.infer_role("角色 阿岚 三视图"), "character")
        self.assertEqual(muse_canvas.infer_role("首帧 / 起幅"), "first")
        self.assertEqual(muse_canvas.infer_role("雨夜街道 场景"), "scene")
        self.assertEqual(muse_canvas.infer_role("运镜参考", "video"), "motion")
        self.assertEqual(muse_canvas.infer_role("未知素材"), "other")

    def test_snapshot_shape(self):
        payload = {
            "projectId": "canvas-1",
            "title": "测试画布",
            "selectedIds": ["a"],
            "nodes": [image_node("a", "角色", 0, 0, "", "image:a")],
            "connections": [],
        }
        snapshot = muse_canvas.snapshot_from_payload(payload)
        self.assertEqual(snapshot.project_id, "canvas-1")
        self.assertEqual(snapshot.title, "测试画布")
        self.assertEqual(snapshot.selected_ids, ["a"])
        self.assertEqual(len(snapshot.nodes), 1)
        self.assertEqual(snapshot.nodes[0].group_id, "")

    def test_export_groups_to_shot_package(self):
        nodes = [
            group_node("shot-group", "镜头 01 雨夜相遇", 0, 0),
            group_node("char-group", "角色 阿岚", 1000, 0),
            image_node("char", "角色 阿岚", 10, 10, "char-group", "image:char"),
            image_node("char-shot", "角色参考", 10, 10, "shot-group", "image:char-shot"),
            image_node("scene", "场景 旧车站", 10, 300, "shot-group", "image:scene"),
            text_node("prompt", "镜头提示词", "雨夜，阿岚站在旧车站，缓慢推近。", 10, 500, "shot-group"),
            image_node("style", "风格 冷暖对比", 1500, 0, "", "image:style"),
        ]
        state = {
            "projectId": "canvas-1",
            "title": "雨夜相遇",
            "nodes": nodes,
            "connections": [],
        }
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp) / "project"
            args = SimpleNamespace(
                canvas_base="http://127.0.0.1:17371",
                data_dir=str(Path(temp) / "canvas-data"),
                project_id=None,
                offline=False,
                fallback_offline=True,
                selected=False,
                ids=None,
                keyword=None,
                all_groups=False,
                duration=10,
                size="9:16",
                slug="rain-night",
                out=str(out),
                force=False,
                json=True,
            )
            with mock.patch.object(muse_canvas, "live_snapshot", return_value=muse_canvas.snapshot_from_payload(state)):
                with mock.patch.object(muse_canvas, "fetch_asset", return_value=(PNG_BYTES, "image/png")):
                    with redirect_stdout(io.StringIO()):
                        code = muse_canvas.export_board(args)
            self.assertEqual(code, 0)
            manifest = json.loads((out / "project.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["title"], "雨夜相遇")
            self.assertEqual(len(manifest["anchors"]), 2)  # 角色组 + 未分组风格图
            self.assertEqual(len(manifest["shots"]), 1)
            shot = manifest["shots"][0]
            self.assertEqual(shot["settings"]["size"], "9:16")
            self.assertIn("缓慢推近", shot["final_prompt"])
            self.assertEqual(len(shot["refs"]), 2)
            self.assertTrue((out / shot["prompt_file"]).is_file())
            markdown = (out / shot["prompt_file"]).read_text(encoding="utf-8")
            self.assertIn(muse_studio.PROMPT_START, markdown)
            self.assertIn("雨夜，阿岚", markdown)
            self.assertTrue((out / "studio-project.json").is_file())
            self.assertTrue((out / "board.md").is_file())

    def test_ref_order_and_tokens(self):
        manifest = {
            "anchors": [
                {"id": "a", "file": "refs/a.png", "kind": "image", "role": "style", "order": 1},
                {"id": "b", "file": "refs/b.png", "kind": "image", "role": "character", "order": 2},
            ],
            "shots": [{
                "id": "shot-01",
                "refs": [
                    {"id": "c", "file": "refs/c.mp4", "kind": "video", "role": "motion", "order": 3},
                    {"id": "d", "file": "refs/d.png", "kind": "image", "role": "first", "order": 4},
                ],
            }],
        }
        shot = manifest["shots"][0]
        ordered = muse_project.refs_for_shot(manifest, shot)
        self.assertEqual([ref["id"] for ref in ordered], ["d", "b", "a", "c"])
        labels = muse_project.token_labels(ordered)
        self.assertEqual([ref["token"] for ref in labels], ["图1", "图2", "图3", "视频1"])

    def test_prompt_block_and_dry_run(self):
        with tempfile.TemporaryDirectory() as temp:
            project_dir = Path(temp)
            refs = project_dir / "refs"
            shots = project_dir / "shots"
            refs.mkdir()
            shots.mkdir()
            (refs / "anchor.png").write_bytes(PNG_BYTES)
            (shots / "shot-01.md").write_text(
                muse_studio.replace_prompt_block(
                    "# 镜头 01\n\n## 参考素材\n- 图1\n",
                    "主体：阿岚。\n场景：雨夜旧车站。",
                ),
                encoding="utf-8",
            )
            manifest = {
                "schema_version": 1,
                "kind": "muse-reference-project",
                "slug": "demo",
                "title": "演示",
                "anchors": [{
                    "id": "ref-0001",
                    "file": "refs/anchor.png",
                    "name": "anchor.png",
                    "source": {"tool": "muse-image"},
                    "kind": "image",
                    "role": "character",
                    "mime": "image/png",
                    "bytes": len(PNG_BYTES),
                    "order": 1,
                }],
                "shots": [{
                    "id": "shot-01",
                    "title": "镜头 01",
                    "prompt_file": "shots/shot-01.md",
                    "final_prompt": "",
                    "settings": {"duration": 10, "size": "9:16"},
                    "refs": [],
                }],
            }
            (project_dir / "project.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.assertEqual(
                muse_studio.shot_prompt(project_dir, manifest["shots"][0]),
                "主体：阿岚。\n场景：雨夜旧车站。",
            )
            args = SimpleNamespace(
                project=str(project_dir),
                shot="1",
                prompt=None,
                prompt_file=None,
                duration=None,
                size=None,
                extra_ref=[],
                extra=None,
                dry_run=True,
                wait=False,
                no_download=False,
                out=None,
                timeout=10,
                poll_interval=1,
                base=None,
                json=True,
            )
            output = io.StringIO()
            with redirect_stdout(output):
                code = muse_studio.command_project_video(args)
            self.assertEqual(code, 0)
            summary = json.loads(output.getvalue())
            self.assertTrue(summary["dry_run"])
            self.assertEqual(summary["shot_id"], "shot-01")
            self.assertEqual(len(summary["references"]), 1)
            self.assertGreater(summary["prompt_chars"], 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
