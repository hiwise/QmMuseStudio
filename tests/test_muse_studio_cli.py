import base64
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools import muse_studio


PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

TEMP_ROOT = ROOT / ".tmp" / "test-muse-studio"
TEMP_ROOT.mkdir(parents=True, exist_ok=True)


class MuseStudioCliTests(unittest.TestCase):
    def test_reference_kind_and_prefix(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            path = Path(temp) / "anchor.png"
            path.write_bytes(PNG_BYTES)
            refs = muse_studio.inspect_references([str(path)])
            self.assertEqual(len(refs), 1)
            self.assertEqual(refs[0]["kind"], "image")
            self.assertEqual(refs[0]["mime"], "image/png")
            encoded = muse_studio.encode_references(refs)
            self.assertTrue(encoded[0].startswith("data:image/png;base64,"))

    def test_reference_limit(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            paths = []
            for index in range(11):
                path = Path(temp) / f"{index}.png"
                path.write_bytes(PNG_BYTES)
                paths.append(str(path))
            with self.assertRaises(muse_studio.StudioError):
                muse_studio.inspect_references(paths)

    def test_empty_reference_rejected(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            path = Path(temp) / "empty.webp"
            path.write_bytes(b"")
            with self.assertRaises(muse_studio.StudioError):
                muse_studio.inspect_references([str(path)])

    def test_mixed_reference_kinds(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            names = ["motion.mp4", "voice.mp3", "script.pdf"]
            paths = []
            for name in names:
                path = Path(temp) / name
                path.write_bytes(b"x")
                paths.append(str(path))
            refs = muse_studio.inspect_references(paths)
            self.assertEqual(
                [item["kind"] for item in refs],
                ["video", "audio", "document"],
            )

    def test_task_url_and_base(self):
        self.assertEqual(
            muse_studio.task_url({"result": {"url": "/v1/media/a.mp4"}}),
            "/v1/media/a.mp4",
        )
        self.assertEqual(
            muse_studio.normalize_base_url("http://127.0.0.1:18610/v1"),
            "http://127.0.0.1:18610",
        )

    def test_prompt_file(self):
        with tempfile.TemporaryDirectory(dir=TEMP_ROOT) as temp:
            path = Path(temp) / "shot.md"
            path.write_text("第一镜：雨夜街道", encoding="utf-8")
            args = type("Args", (), {
                "prompt": None,
                "prompt_file": str(path),
            })()
            self.assertEqual(muse_studio.read_prompt(args), "第一镜：雨夜街道")


if __name__ == "__main__":
    unittest.main(verbosity=2)
