from pathlib import Path
import tempfile
import unittest

from PIL import Image

from painting_restore import rendering
from painting_restore.tasks import Job, choose, execute


class OriginalResourceTest(unittest.TestCase):
    def test_catalog_and_direct_jobs_exclude_variants(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundles"
            for kind in ("painting", "spinepainting", "live2d"):
                directory = root / kind
                directory.mkdir(parents=True)
                for name in ("ship", "ship_HX", "ship-hx", "ship_hx_front", "ship_shophx", "ship_asmr"):
                    (directory / name).touch()
            for kind in ("painting", "spine", "live2d"):
                self.assertEqual(choose(root, asset_kind=kind), ("ship", "ship_asmr"))
                with self.assertRaises(ValueError):
                    choose(root, ["ship_hx"], asset_kind=kind)
            out = Path(tmp) / "out"
            self.assertEqual(execute(Job(root, out, ("ship_hx",)))[0].status, "失败")
            self.assertFalse(out.exists())

    def test_layer_fallback_excludes_variant_texture(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "ship_a_hx_tex").touch()
            original = folder / "ship_b_tex"
            original.touch()
            prefab = rendering.PaintingPrefab("ship", folder / "ship")
            paths = rendering._layer_paths(prefab, "ship")
            self.assertEqual([path for path in paths if path.is_file()], [original])

    def test_npc_paintings_are_excluded_from_catalogs_and_direct_jobs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "bundles"
            out = Path(tmp) / "out"
            npc_names = ("npcship_2_n", "ship_2_NPC", "ship-npc-front")
            for mode, directory in (("painting", "painting"), ("spine", "spinepainting"), ("live2d", "live2d")):
                with self.subTest(mode=mode):
                    assets = root / directory
                    assets.mkdir(parents=True)
                    ordinary = ("other_2_n", "ship_2", "ship_npcname")
                    for name in (*ordinary, *npc_names):
                        (assets / name).touch()
                    self.assertEqual(choose(root, asset_kind=mode), ordinary)
                    for name in npc_names:
                        with self.assertRaisesRegex(ValueError, "找不到指定资源"):
                            choose(root, [name], asset_kind=mode)
                    results = execute(Job(root, out, npc_names, asset_kind=mode))
                    self.assertTrue(all(result.status == "失败" and "NPC" in result.detail for result in results))
                    self.assertFalse(out.exists())

            (root / "bg").mkdir()
            (root / "bg" / "npc_story").touch()
            self.assertEqual(choose(root, asset_kind="background"), ("bg__npc_story",))

    def test_unpacked_restoration_excludes_npc_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            graphics, meshes, output = (root / name for name in ("textures", "meshes", "out"))
            graphics.mkdir()
            meshes.mkdir()
            obj = "v 0 0 0\nv -2 0 0\nv 0 2 0\nvt 0 0\nvt 1 0\nvt 0 1\nf 1/1/1 2/2/1 3/3/1\n"
            for name in ("ship_2", "npcship_2", "ship_2_npc"):
                Image.new("RGBA", (2, 2), "white").save(graphics / (name + ".png"))
                (meshes / (name + "-mesh.obj")).write_text(obj, encoding="utf8")
            self.assertEqual(rendering.restore_unpacked(str(graphics), str(meshes), str(output)), ["ship_2"])
            self.assertEqual([file.name for file in output.iterdir()], ["ship_2.png"])

    def test_material_only_bundles_are_not_paintings(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        def load(path):
            kinds = ("GameObject", "Material") if Path(path).name == "mat_v2f1" else ("AssetBundle", "Material")
            return None, {i: SimpleNamespace(type=SimpleNamespace(name=k)) for i, k in enumerate(kinds)}

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "painting"
            folder.mkdir()
            for n in ("mat", "mat_v1f1", "mat_v2f1", "matilda"):
                (folder / n).touch()
            with patch.object(rendering, "_load_ab", side_effect=load):
                self.assertEqual(rendering.find_paintings(folder), ["mat_v2f1", "matilda"])
