import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from dataclasses import replace
from PIL import Image

from painting_restore.tasks import Job, execute
from painting_restore.bundle_source import bundle_exists, bundle_input


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        env = patch.dict("os.environ", {"LOCALAPPDATA": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.job = Job(self.root / "AssetBundles", self.root / "out", ("ship",), mode="changed")
        self.job.root.mkdir()
        self.source = self.job.root / "shared_tex"
        self.source.write_bytes(b"old")

    def render(self, job, name, stage, folder):
        bundle_input(self.source)
        bundle_exists(self.job.root / "optional_face")
        Image.new("RGB", (2, 2), "red").save(folder / "ship.png")
        return []

    def test_options_inputs_outputs_and_modes(self):
        with patch("painting_restore.tasks.process", side_effect=self.render):
            def run(**kw):
                return execute(replace(self.job, **kw))[0].status
            self.assertEqual(run(), "成功")
            self.assertEqual(run(), "已跳过")
            self.source.write_bytes(b"new texture")
            self.assertEqual(run(mode="new"), "已跳过")
            self.assertEqual(run(mode="missing"), "已跳过")
            self.assertEqual(run(), "成功")
            (self.job.root / "optional_face").touch()
            self.assertEqual(run(), "成功")
            self.assertEqual(run(layers=True), "成功")
            (self.job.output / "ship/ship.png").unlink()
            self.assertEqual(run(mode="missing"), "成功")
            self.assertEqual(run(output=self.root / "other"), "成功")

    def test_failure_is_retried(self):
        with patch("painting_restore.tasks.process", side_effect=ValueError("bad")):
            self.assertEqual(execute(self.job)[0].status, "失败")
        with patch("painting_restore.tasks.process", side_effect=self.render):
            self.assertEqual(execute(self.job)[0].status, "成功")
