from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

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
            with patch.object(rendering, "_load_ab", return_value=(None, {})) as load:
                rendering.load_layer_assets(tmp, "ship", "ship")
                load.assert_called_once_with(str(original))
            rendering._AB_CACHE.pop(str(original), None)
