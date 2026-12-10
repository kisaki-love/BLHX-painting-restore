from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from painting_restore import rendering, tasks
from painting_restore.bundle_source import (
    bundle_directory_exists,
    bundle_exists,
    bundle_input,
    bundle_names,
    bundle_stamp,
)


def write_apk(path, bundles):
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as archive:
        for name, payload in bundles.items():
            archive.writestr("assets/AssetBundles/" + name, payload)


class BundleSourceTests(unittest.TestCase):
    def test_names_merge_installed_apk_and_loose_files(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp)
            root = package / "files" / "AssetBundles"
            painting = root / "painting"
            painting.mkdir(parents=True)
            loose = painting / "Ship"
            loose.write_bytes(b"downloaded")
            (painting / "local_only").write_bytes(b"local")
            (painting / "not_a_file").mkdir()
            write_apk(package / "安装包" / "base.apk", {
                "painting/ship.ys": b"built-in",
                "painting/legacy.ys": b"legacy",
                "painting/legacy_n.ys": b"legacy-layer",
                "painting/legacy_hx.ys": b"legacy-alternate",
                "painting/legacy_tex.ys": b"legacy-texture",
                "painting/nested/child.ys": b"nested",
                "painting/../escape.ys": b"ignore",
                "painting/readme.txt": b"ignore",
                "dependencies.ys": b"manifest",
            })

            self.assertEqual(
                bundle_names(painting),
                ("Ship", "legacy", "legacy_hx", "legacy_n", "legacy_tex", "local_only"),
            )
            self.assertEqual(rendering.find_paintings(painting), ["Ship", "legacy", "local_only"])
            self.assertEqual(bundle_input(loose), str(loose))
            self.assertEqual(bundle_input(str(painting / "legacy")), b"legacy")
            self.assertEqual(bundle_input(root / "dependencies"), b"manifest")
            self.assertEqual(bundle_names(root), ("dependencies",))
            self.assertFalse(bundle_exists(root / "escape"))
            self.assertFalse((painting / "legacy").exists())

    def test_locate_prefers_the_existing_download_tree(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp)
            root = package / "files" / "AssetBundles"
            (root / "live2d").mkdir(parents=True)
            write_apk(package / "安装包" / "base.apk", {"painting/legacy.ys": b"legacy"})

            self.assertEqual(tasks.locate(package), root.resolve())
            self.assertEqual(tasks.locate(package / "files"), root.resolve())
            self.assertEqual(tasks.locate(root), root.resolve())
            self.assertTrue(bundle_directory_exists(root / "painting"))
            self.assertFalse(bundle_directory_exists(root / "paintingface"))

    def test_apk_only_catalog_prefers_base_and_ignores_broken_archives(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp)
            apk = package / "base.apk"
            write_apk(apk, {"painting/legacy.ys": b"base"})
            write_apk(package / "00_split.apk", {
                "painting/legacy.ys": b"duplicate",
                "painting/second.ys": b"split",
            })
            (package / "bad.apk").write_bytes(b"not a zip")
            root = tasks.locate(package)
            painting = root / "painting"

            self.assertFalse(root.exists())
            self.assertEqual(bundle_names(painting), ("legacy", "second"))
            self.assertEqual(bundle_input(painting / "legacy"), b"base")
            self.assertEqual(bundle_input(painting / "SECOND"), b"split")
            with self.assertRaises(FileNotFoundError):
                bundle_stamp(painting / "missing")

    def test_replacing_apk_invalidates_the_index(self):
        with TemporaryDirectory() as tmp:
            package = Path(tmp)
            painting = package / "files" / "AssetBundles" / "painting"
            apk = package / "base.apk"
            write_apk(apk, {"painting/legacy.ys": b"original"})
            before = bundle_stamp(painting / "legacy")
            self.assertEqual(bundle_names(painting), ("legacy",))

            replacement = package / "replacement.apk"
            write_apk(replacement, {
                "painting/legacy.ys": b"updated",
                "painting/another.ys": b"new",
            })
            replacement.replace(apk)

            self.assertNotEqual(bundle_stamp(painting / "legacy"), before)
            self.assertEqual(bundle_names(painting), ("another", "legacy"))
            self.assertEqual(bundle_input(painting / "legacy"), b"updated")
