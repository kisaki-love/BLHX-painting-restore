import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace
from contextlib import ExitStack
from unittest.mock import patch

from PIL import Image

from painting_restore import rendering as restore
from painting_restore.tasks import Job, execute


class ExpressionExportTest(unittest.TestCase):
    def test_default_face_is_applied_over_opaque_painting(self):
        base = Image.new("RGBA", (5, 5), "white")
        explicit = Image.new("RGBA", (2, 2), "blue")
        numbered = Image.new("RGBA", (2, 2), "red")
        for ref, expected in ((42, explicit), (0, numbered)):
            with self.subTest(ref=ref), tempfile.TemporaryDirectory() as folder:
                path = Path(folder)
                prefab = SimpleNamespace(layers=["body"], face_rect=(1, 2, 2, 2), face_sprite_pid=ref)
                job = Job(path / "assets", path / "out", ("ship",), expressions=False)
                with (patch.object(restore, "read_prefab", return_value=prefab),
                      patch.object(restore, "composite", return_value=(base.copy(), [])),
                      patch.object(restore, "load_face_pack", return_value=({"0": numbered, "1": explicit}, {42: explicit})),
                      patch.object(restore, "align_face") as align):
                    self.assertEqual(execute(job)[0].status, "成功")
                    align.assert_not_called()
                with Image.open(job.output / "ship" / "ship.png") as painting:
                    self.assertEqual(painting.crop((1, 2, 3, 4)).tobytes(), expected.tobytes())

    def test_plan_before_composition(self):
        base = Image.new("RGBA", (5, 5), "white")
        default = Image.new("RGBA", (2, 2), "black")
        first = Image.new("RGBA", (2, 2), "red")
        second = first.copy()
        second.putpixel((0, 0), (255, 0, 0, 128))
        faces = [first, default.copy(), first.copy(), second]
        def compose(prefab, *, probe, **kwargs):
            probe["hole"] = True
            return base.copy(), []
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "out" / "ship"
            root.mkdir(parents=True)
            job = Job(Path(folder) / "assets", root.parent, ("ship",), align=False)
            for filename in ("ship_exp.png", "ship_exp_3.png", "ship_exp_notes.png"):
                base.save(root / filename)
            with ExitStack() as mocks:
                prefab = SimpleNamespace(layers=["body"], face_rect=(1, 2, 2, 2), face_sprite_pid=0)
                mocks.enter_context(patch.object(restore, "read_prefab", return_value=prefab))
                mocks.enter_context(patch.object(restore, "composite", side_effect=compose))
                mocks.enter_context(patch.object(restore, "load_face_pack", return_value=(dict(enumerate(faces)), {})))
                mocks.enter_context(patch.object(restore, "pick_default_face", return_value=default))
                draw = mocks.enter_context(patch.object(restore, "paste_face", wraps=restore.paste_face))
                self.assertEqual(execute(job)[0].status, "成功")
                self.assertEqual([call.args[2] for call in draw.call_args_list], [default, first, second])
                for i, face in enumerate((first, second), 1):
                    expected = base.copy()
                    expected.alpha_composite(face, (1, 2))
                    with Image.open(root / f"ship_exp_{i}.png") as exported:
                        self.assertEqual(exported.tobytes(), expected.tobytes())
                self.assertFalse((root / "ship_exp.png").exists())
                self.assertFalse((root / "ship_exp_3.png").exists())
                self.assertEqual(execute(replace(job, expressions=False))[0].status, "成功")
            self.assertEqual(sorted(p.name for p in root.iterdir()), ["ship.png", "ship_exp_notes.png"])

    def test_centered_unused_face_node_is_not_a_missing_face(self):
        def compose(prefab, *, probe, **kwargs):
            probe["hole"] = True
            return Image.new("RGBA", (301, 201), "green"), []
        with tempfile.TemporaryDirectory() as tmp:
            job = Job(Path(tmp) / "data", Path(tmp) / "out", ("ship",), check=True)
            for x, pid, expected in [(100.5, 0, "成功"), (95, 0, "部分完成"), (100.5, 42, "部分完成")]:
                prefab = SimpleNamespace(layers=["ship"], face_rect=(x, 50.5, 100, 100), face_sprite_pid=pid)
                with (patch.object(restore, "read_prefab", return_value=prefab),
                      patch.object(restore, "composite", side_effect=compose)):
                    self.assertEqual(execute(job)[0].status, expected)

    def test_blank_result_keeps_previous_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            job = Job(Path(tmp) / "data", Path(tmp) / "out", ("ship",))
            previous = job.output / "ship" / "ship.png"
            previous.parent.mkdir(parents=True)
            previous.write_bytes(b"existing")
            prefab = SimpleNamespace(layers=["ship"], face_rect=None)
            with (patch.object(restore, "read_prefab", return_value=prefab),
                  patch.object(restore, "composite", return_value=(Image.new("RGBA", (5, 5)), ["ship"]))):
                result, = execute(job)
            self.assertEqual(result.status, "失败")
            self.assertIn("APK", result.detail)
            self.assertEqual(previous.read_bytes(), b"existing")
