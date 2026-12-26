from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from painting_restore.dynamic_assets import catalog, export_background
from painting_restore.tasks import Job, choose, locate, publish


class BackgroundCatalogTest(unittest.TestCase):
    def test_background_only_install_and_login_routing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "files" / "AssetBundles"
            for relative in ["bg/intro", "loadingbg/loginbg_1031", "loadingbg/bg_1",
                             "loadingbg_hx/bg_1", "loadingbg/bg_1.manifest", "newloading/loading_01",
                             "bg/intro_HX", "loadingbg/bg_build_1_hx", "gallerypic/bg_1",
                             "gallerypic/bg_1_t", "gallerypic/anniversary_hx", "mangapic/99", "storymap/map_1",
                             "clutter/logo", "clutter/assigned_bg_login_year", "clutter/some_button",
                             "updatebg/patch_day", "newloading/loading_data"]:
                f = root / relative
                f.parent.mkdir(parents=True, exist_ok=True)
                f.touch()
            self.assertEqual(locate(tmp), root.resolve())
            self.assertEqual(catalog(root, "startup"), (
                "clutter__assigned_bg_login_year", "clutter__logo", "loadingbg__loginbg_1031",
                "updatebg__patch_day"))
            self.assertEqual(set(catalog(root, "background")), {
                "bg__intro", "gallerypic__bg_1", "loadingbg__bg_1", "mangapic__99",
                "newloading__loading_01", "storymap__map_1"})
            self.assertEqual(choose(root, ["bg__intro"], asset_kind="background"), ("bg__intro",))

    def test_known_login_asset_can_locate_a_partial_package(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "AssetBundles"
            clutter = root / "clutter"
            clutter.mkdir(parents=True)
            (clutter / "assigned_bg_login_year").touch()
            self.assertEqual(locate(tmp), root.resolve())
            job = Job(root, Path(tmp), ("clutter__some_button",), asset_kind="startup")
            with self.assertRaisesRegex(ValueError, "无法识别背景资源"):
                export_background(job, job.names[0], lambda _: None, Path(tmp))

    def test_original_companion_replaces_default_but_preserves_other_regions(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            name = "loadingbg__bg_1"
            job = Job(out, out, (name,), asset_kind="background")
            asset = "ArtResource/Atlas/LoadingBG/bg_1.jpg"
            paths = [f"Assets/{asset}", f"Assets/ResCategories/HX/{asset}",
                     f"Assets/ResCategories/FanHX/{asset}", f"Assets/ResCategories/JP/{asset}"]
            texture_kind = SimpleNamespace(name="Texture2D")
            objects = {}
            for pid in range(1, 6):
                def read(value=pid):
                    return SimpleNamespace(m_Name="bg_1", m_Width=1, m_Height=1,
                                           image=Image.new("RGB", (1, 1), (value, 0, 0)))
                objects[pid] = SimpleNamespace(path_id=pid, type=texture_kind, read=read)
            env = SimpleNamespace(container=dict(zip(paths, objects.values())))
            with patch("painting_restore.dynamic_assets.rendering._load_ab", return_value=(env, objects)):
                export_background(job, name, lambda _: None, out)
            values = []
            for path in sorted(out.glob("*.png")):
                with Image.open(path) as img:
                    values.append(img.getpixel((0, 0))[0])
            self.assertEqual(values, [3, 5, 4])

    def test_storymap_writes_background_sprite_instead_of_its_atlas(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            name = "storymap__map_1"
            job = Job(out, out, (name,), asset_kind="background")
            objects = {}
            for pid, (label, kind, size) in enumerate([
                ("atlas", "Texture2D", (16, 16)), ("button", "Sprite", (2, 2)),
                ("first_day", "Sprite", (12, 8)), ("first_day_hx", "Sprite", (15, 10)),
            ], 1):
                def read(label=label, size=size):
                    return SimpleNamespace(m_Name=label, m_Rect=SimpleNamespace(width=size[0], height=size[1]),
                                           image=Image.new("RGB", size))
                objects[pid] = SimpleNamespace(path_id=pid, type=SimpleNamespace(name=kind), read=read)
            with patch("painting_restore.dynamic_assets.rendering._load_ab",
                       return_value=(SimpleNamespace(container={}), objects)):
                export_background(job, name, lambda _: None, out)
            self.assertEqual([path.name for path in out.iterdir()], [name + ".png"])
            with Image.open(out / (name + ".png")) as img:
                self.assertEqual(img.size, (12, 8))

    def test_flat_publish_refreshes_only_the_selected_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp)
            target = parent / "out"
            stage = parent / "new"
            target.mkdir()
            stage.mkdir()
            for name in ("bg__intro.png", "bg__intro~2.png", "bg__intro~12.png", "bg__intro_2.png", "bg__intro~~2.png"):
                (target / name).write_bytes(b"original")
            (stage / "bg__intro.png").write_bytes(b"updated")
            publish(stage, target, "bg__intro", flat_images=True)
            self.assertEqual(sorted(p.name for p in target.iterdir()), ["bg__intro.png", "bg__intro_2.png", "bg__intro~~2.png"])
            self.assertEqual((target / "bg__intro.png").read_bytes(), b"updated")
