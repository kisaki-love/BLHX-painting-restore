from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from painting_restore.sync.local import compare


class LocalSnapshots(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")})
        env.start()
        self.addCleanup(env.stop)
        self.folder = self.root / "files/AssetBundles/painting"
        self.folder.mkdir(parents=True)
        (self.folder / "ship").write_bytes(b"one")

    def test_manual_updates_without_manifests(self):
        (self.folder / "old").touch()
        first = compare(self.root)
        self.assertIsNone(first.previous)
        first.save()
        (self.folder / "ship").write_bytes(b"changed")
        (self.folder / "old").unlink()
        (self.folder / "new").touch()
        delta = compare(self.root / "files")
        self.assertEqual(delta.changes, {"painting/ship":"修改", "painting/old":"移除", "painting/new":"新增"})
        self.assertEqual(compare(self.folder.parent).changes, delta.changes)
        delta.save()
        self.assertFalse(compare(self.root).changes)

    def test_apk_override_and_cancel(self):
        def archive(data):
            with ZipFile(self.root / "base.apk", "w") as z:
                for n in ("ship", "other"):
                    z.writestr("assets/AssetBundles/painting/" + n + ".ys", data)
        archive(b"abc")
        compare(self.root).save()
        archive(b"xyz")
        with self.assertRaises(RuntimeError):
            compare(self.root, stopped=lambda: True)
        self.assertEqual(compare(self.root).changes, {"painting/other":"修改"})
