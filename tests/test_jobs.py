from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from painting_restore.tasks import Job, execute, publish


class Transactions(unittest.TestCase):
    def test_cancel_does_not_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            out=Path(folder)/"out"
            old=out/"ship"
            old.mkdir(parents=True)
            (old/"ship.png").write_bytes(b"previous")
            cancel = []
            def work(job,name,stage,staging):
                (staging/"ship.png").write_bytes(b"incomplete")
                cancel.append(True)
                stage("保存表情 1")
            job=Job(Path(folder)/"resources",out,("ship","next"))
            with patch("painting_restore.tasks.process", side_effect=work):
                results=execute(job,stopped=lambda: bool(cancel))
            self.assertEqual([r.status for r in results],["取消","取消"])
            self.assertEqual([r.paths for r in results], [(), ()])
            self.assertEqual((old/"ship.png").read_bytes(),b"previous")
            self.assertEqual(list(out.iterdir()),[old])

    def test_rollback_mid_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            old=root/"ship"
            new=root/"new"
            old.mkdir()
            new.mkdir()
            for name in ["ship.png","ship_exp_1.png"]:
                (old/name).write_bytes(b"old")
                (new/name).write_bytes(b"new")
            original=Path.rename
            def fail(path,target):
                if path==new/"ship_exp_1.png":
                    raise PermissionError("locked")
                return original(path,target)
            with patch.object(Path,"rename",fail), self.assertRaises(PermissionError):
                publish(new,old,"ship")
            self.assertEqual([p.read_bytes() for p in old.iterdir()],[b"old",b"old"])

    def test_unwritable_destination_and_empty_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            dest=Path(folder)/"regular-file"
            dest.touch()
            job=Job(Path(folder)/"resources",dest,("a","b"))
            self.assertEqual([r.status for r in execute(job)],["失败","失败"])
            with self.assertRaises(ValueError):
                execute(Job(job.root,dest,()))

    def test_dynamic_partial_result_reports_actual_suffixed_directory(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            destination = root / "out" / "live2d"
            previous = destination / "ship"
            previous.mkdir(parents=True)
            (destination / "ship (2)").write_bytes(b"unrelated")
            (previous / "manifest.json").write_bytes(b"previous")

            def export(job, name, stage, staging, notes):
                (staging / "manifest.json").write_bytes(b"partial")
                return ["缺少动作"]

            events = []
            job = Job(root / "resources", root / "out", ("ship",), asset_kind="live2d")
            with patch("painting_restore.tasks.dynamic_assets.export_assets", side_effect=export):
                result, = execute(job, notify=events.append)
            expected = destination / "ship (3)"
            self.assertEqual(result.status, "部分完成")
            self.assertEqual(result.paths, (expected,))
            self.assertEqual(events[-1].result.paths, result.paths)
            self.assertEqual((expected / "manifest.json").read_bytes(), b"partial")
            self.assertEqual((previous / "manifest.json").read_bytes(), b"previous")

    def test_flat_result_reports_only_files_published_this_run(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            destination = root / "out"
            destination.mkdir()
            stale = destination / "bg__intro~3.png"
            unrelated = destination / "bg__other.png"
            stale.touch()
            unrelated.touch()
            published = ("bg__intro.png", "bg__intro~2.png")

            def export(job, name, stage, staging, notes):
                for filename in reversed(published):
                    (staging / filename).touch()
                return []

            job = Job(root / "resources", destination, ("bg__intro",), asset_kind="background")
            with patch("painting_restore.tasks.dynamic_assets.export_assets", side_effect=export):
                result, = execute(job)
            self.assertEqual(result.paths, tuple(destination / name for name in published))
            self.assertTrue(all(path.is_file() for path in result.paths))
            self.assertFalse(stale.exists())
            self.assertTrue(unrelated.exists())

    def test_static_result_and_check_report_point_to_published_outputs(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            out = root / "out"

            def process(job, name, stage, staging):
                if staging:
                    (staging / f"{name}.png").touch()
                return []

            events = []
            check_job = Job(root / "resources", out, ("ship",), check=True, report_name="重试.txt")
            with patch("painting_restore.tasks.process", side_effect=process):
                exported, = execute(Job(check_job.root, out, check_job.names))
                checked, = execute(check_job, notify=events.append)

            self.assertEqual(exported.paths, (out / "ship",))
            report = out / "重试.txt"
            self.assertEqual(checked.paths, (report,))
            self.assertEqual(events[-1].result.paths, ())
            self.assertEqual(report.read_text(encoding="utf-8-sig"), str(checked) + "\n")

    def test_duplicate_layers_are_not_overwritten(self):
        from types import SimpleNamespace
        from PIL import Image
        prefab = SimpleNamespace(layers=["body"], face_rect=None)
        def compose(pf, *, export_layer, **kwargs):
            export_layer("part", Image.new("RGBA", (4, 4), (255, 255, 255, 0)))
            for label, color in [("part", "red"), ("part", "blue"), ("part_2", "green")]:
                export_layer(label, Image.new("RGBA", (1, 1), color))
            return Image.new("RGBA", (1, 1), "red"), []
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            job = Job(base / "assets", base / "out", ("ship",), layers=True)
            with (patch("painting_restore.rendering.read_prefab", return_value=prefab),
                  patch("painting_restore.rendering.composite", side_effect=compose)):
                for _ in range(2):
                    self.assertEqual(execute(job)[0].status, "成功")
            colors = set()
            for p in (job.output / "ship").glob("ship__layer__*.png"):
                with Image.open(p) as image:
                    colors.add(image.getpixel((0, 0)))
            self.assertEqual(colors, {(255, 0, 0, 255), (0, 0, 255, 255), (0, 128, 0, 255)})
