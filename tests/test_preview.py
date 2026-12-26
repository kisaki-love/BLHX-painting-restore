from concurrent.futures import CancelledError
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

from painting_restore import preview, rendering, tasks


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.root = self.directory / "AssetBundles"
        self.pf = rendering.PaintingPrefab("ship", self.root / "painting" / "ship")
        self.pf.canvas = (5, 6)
        self.pf.layers = [
            dict(name="part", bitmap=(Image.new("RGBA", (6, 4), "blue"), -1, 2)),
            dict(name="part", bitmap=(Image.new("RGBA", (3, 4), (255, 0, 0, 128)), 3, -1)),
            dict(name="dummy", bitmap=(Image.new("RGBA", (4, 4)), 0, 0)),
        ]
        for mock in (patch.object(rendering, "read_prefab", return_value=self.pf),
                     patch.object(rendering, "layer_bitmap", side_effect=lambda _, layer, fn: layer["bitmap"])):
            mock.start()
            self.addCleanup(mock.stop)

    def test_default_render_matches_export_and_each_layer_keeps_position(self):
        image = preview.load(self.root, "ship")
        self.assertEqual(image.layers, ["part", "part_2"])
        self.assertEqual(image.faces, ["默认表情"])
        self.assertIsNone(image.face_layer)
        self.assertEqual(image.thumbnail(1).size, (3, 4))
        self.assertFalse(list(self.directory.iterdir()))
        self.export()
        with Image.open(self.directory / "ship.png") as saved:
            for _ in range(2):
                with image.render() as result:
                    self.assertEqual(result.tobytes(), saved.tobytes())
        with image.render({0}) as result:
            self.assertEqual(result.getbbox(), (3, 0, 5, 3))
        with image.render({1}) as result:
            self.assertEqual(result.getbbox(), (0, 2, 5, 6))
        with image.render({0, 1}) as result:
            self.assertIsNone(result.getbbox())

    def export(self):
        job = tasks.Job(self.root, self.directory, ("ship",))
        self.assertEqual(tasks.process(job, "ship", lambda _: None, self.directory), [])

    def test_default_face_and_deduplicated_expressions(self):
        self.pf.face_sprite_pid = 42
        self.pf.face_rect = (1, 2, 2, 2)
        named = Image.new("RGBA", (2, 2), "green")
        exact = Image.new("RGBA", (2, 2), "yellow")
        faces = {"0": named, "1": named.copy(), "2": exact}
        with patch.object(rendering, "load_face_pack", return_value=(faces, {42: exact})):
            image = preview.load(self.root, "ship")
            self.export()
        self.assertEqual(image.faces, ["默认表情", "表情 1"])
        self.assertEqual(image.face_layer, 2)
        for index, file in enumerate(["ship.png", "ship_exp_1.png"]):
            with image.render(face=index) as result, Image.open(self.directory / file) as saved:
                self.assertEqual(result.tobytes(), saved.tobytes())
            with image.render({image.face_layer}, face=index) as result:
                self.assertEqual(result.getpixel((1, 3)), (0, 0, 255, 255))

    def test_aligned_expression_and_embedded_default(self):
        self.pf.face_rect = (1, 2, 2, 2)
        face = Image.new("RGBA", (2, 2), "green")
        with (patch.object(rendering, "load_face_pack", return_value=({"1": face}, {})),
              patch.object(rendering, "align_face", return_value=(1, -1))):
            image = preview.load(self.root, "ship")
            self.export()
        with image.render(face=1) as result, Image.open(self.directory / "ship_exp_1.png") as export:
            self.assertEqual(result.tobytes(), export.tobytes())
        with image.render({0, 1}, face=1) as result:
            self.assertEqual(result.getbbox(), (2, 2, 4, 4))

    def test_save_is_exclusive_and_independent(self):
        image = preview.load(self.root, "ship")
        path = self.directory / "picture.png"
        with self.assertRaises(ValueError):
            image.save(path, {0, 1})
        self.assertFalse(path.exists())
        image.save(path, {0})
        with self.assertRaises(FileExistsError):
            image.save(path)
        with Image.open(path) as saved:
            self.assertEqual(saved.getbbox(), (3, 0, 5, 3))
            self.assertEqual(saved.mode, "RGBA")
        self.assertEqual(list(self.directory.iterdir()), [path])

    def test_failure_does_not_leave_partial_png(self):
        image = preview.load(self.root, "ship")
        path = self.directory / "picture.png"
        with patch.object(Image.Image, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                image.save(path)
        self.assertFalse(path.exists())

    def test_cancellation_and_scope(self):
        for name in ("../ship", "npc_ship", "ship_hx"):
            with self.assertRaises(ValueError):
                preview.load(self.root, name)
        with self.assertRaises(CancelledError):
            preview.load(self.root, "ship", stopped=lambda: True)
        image = preview.load(self.root, "ship")
        with self.assertRaises(CancelledError):
            image.render(stopped=lambda: True)
