from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from painting_restore import rendering


def object_reader(cab, path_id, kind, value):
    return SimpleNamespace(assets_file=SimpleNamespace(name=cab), path_id=path_id,
                           type=SimpleNamespace(name=kind), read=lambda: value)


class PaintingAssetsTest(unittest.TestCase):
    def test_resolves_the_sprite_texture_and_referenced_mesh(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary) / "painting"
            directory.mkdir()
            prefab = rendering.PaintingPrefab("ship", directory / "ship")
            same_name = directory / "body_tex"
            referenced = directory / "actual_tex"
            same_name.touch()
            referenced.touch()
            wrong = object_reader("wrong-cab", 1, "Sprite", None)
            sprite = object_reader("source-cab", 1, "Sprite", SimpleNamespace(
                m_Name="body", m_RD=SimpleNamespace(texture=SimpleNamespace(file_id=0, path_id=2)),
                m_Rect=SimpleNamespace(x=0, y=0, width=3, height=2)))
            tex = Image.new("RGBA", (3, 2), "green")
            texture = object_reader("source-cab", 2, "Texture2D", SimpleNamespace(m_Name="body", image=tex))
            other_texture = object_reader("source-cab", 3, "Texture2D", None)
            first_mesh = object_reader("source-cab", 4, "Mesh", SimpleNamespace(export=lambda: "first"))
            selected_mesh = object_reader("source-cab", 5, "Mesh", SimpleNamespace(export=lambda: "selected"))
            packs = {str(same_name): [wrong],
                     str(referenced): [other_texture, first_mesh, sprite, selected_mesh, texture]}
            layer = {"name": "body", "sprite": ("source-cab", 1), "mesh": ("source-cab", 5), "has_mesh": True}

            def load(path):
                return SimpleNamespace(objects=packs[path]), {}

            with (patch.object(rendering, "_load_ab", side_effect=load),
                  patch.object(rendering, "game_dependencies", return_value={"painting/ship": ("painting/actual_tex",)})):
                self.assertEqual(rendering.load_layer_assets(prefab, layer), (tex, "selected", (0, 0, 3, 2)))
                self.assertEqual(rendering.load_layer_assets(prefab, dict(layer, mesh=None, has_mesh=False)),
                                 (tex, None, (0, 0, 3, 2)))
                self.assertEqual(rendering.load_layer_assets(prefab, dict(layer, mesh=("source-cab", 9))),
                                 (None, None, None))

    def test_plain_sprite_uses_layout_instead_of_placeholder_raw_size(self):
        prefab = SimpleNamespace(canvas=(12, 8))
        layer = {"name": "bg", "rect": (1, 1, 10, 6), "raw": (4, 4)}
        source = Image.new("RGBA", (20, 12), "blue")
        with patch.object(rendering, "load_layer_assets", return_value=(source, None, (0, 0, 20, 12))):
            image, x, y = rendering.layer_bitmap(prefab, layer)
        self.assertEqual(image.size, (10, 6))
        self.assertEqual((x, y), (1, 1 + rendering.Y_BIAS))
