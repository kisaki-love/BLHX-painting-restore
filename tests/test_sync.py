import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from painting_restore.sync.mumu import REMOTE, Manager, external_process
from painting_restore.sync.transfer import apply, plan, history, parse, APK


class Device:
    def __init__(self):
        self.files = {"painting/ship": b"hero", "paintingface/ship": b"face", "cue/music": b"skip"}
        self.downloads = []
        self.bad = False

    def metadata(self):
        rows = [f"{n},{len(b)},{hashlib.md5(b).hexdigest()}" for n, b in self.files.items()]
        return {"hashes.csv": "\n".join(rows).encode(), "version.txt": b"9.1"}

    def apk(self):
        return "/base.apk", 3, hashlib.sha256(b"apk").hexdigest()

    def pull(self, source, target):
        self.downloads.append(source)
        data = b"apk" if source == "/base.apk" else self.files[source.removeprefix(REMOTE + "/AssetBundles/")]
        target.write_bytes(b"wrong" if self.bad else data)


class SyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "game"
        self.ship = self.root / "files/AssetBundles/painting/ship"
        self.device = Device()

    def test_switch_scope_changes_and_removals(self):
        d = self.device
        first = plan(d, self.root, include_apk=True)
        self.assertEqual(set(first.changes), {"painting/ship", "paintingface/ship", APK})
        apply(d, first)
        self.assertEqual((self.root / APK).read_bytes(), b"apk")
        self.assertFalse(plan(d, self.root, include_apk=True).changes)
        full = plan(d, self.root, full=True)
        self.assertEqual(list(full.changes), ["cue/music"])
        apply(d, full)
        d.files["cue/music"] = b"next"
        d.files["painting/ship"] = b"hero2"
        del d.files["paintingface/ship"]
        updated = plan(d, self.root)
        self.assertEqual(updated.removed, ["paintingface/ship"])
        apply(d, updated)
        self.assertEqual(self.ship.read_bytes(), b"hero2")
        self.assertTrue((self.root / "files/AssetBundles/paintingface/ship").exists())
        self.assertEqual(list(plan(d, self.root, full=True).changes), ["cue/music"])
        self.assertEqual(len(history(self.root)), 3)

    def test_corrupt_download_does_not_replace_good_file(self):
        d = self.device
        apply(d, plan(d, self.root))
        d.files["painting/ship"] = b"next"
        d.bad = True
        with self.assertRaisesRegex(RuntimeError, "校验失败"):
            apply(d, plan(d, self.root))
        self.assertEqual(self.ship.read_bytes(), b"hero")
        self.assertEqual(len(history(self.root)), 1)

    def test_interruption_and_reuse(self):
        d = self.device
        changes = plan(d, self.root)
        with self.assertRaisesRegex(RuntimeError, "取消"):
            apply(d, changes, stopped=lambda: len(d.downloads) == 1)
        self.assertFalse(self.ship.exists())
        apply(d, changes)
        self.assertEqual(len(d.downloads), 2)
        self.ship.write_bytes(b"oops")
        self.assertEqual(list(plan(d, self.root, verify=True).changes), ["painting/ship"])

    def test_source_changed(self):
        d = self.device
        changes = plan(d, self.root)
        d.files["painting/another"] = b"missing"
        with self.assertRaisesRegex(RuntimeError, "正在更新"):
            apply(d, changes)
        self.assertFalse(self.ship.exists())

    def test_untrusted_paths(self):
        for n in ("../bad", "a/../b", "a//b", "/b", "C:/foo", "x\\y", "a/NUL", "a/b."):
            with self.subTest(n=n), self.assertRaises(ValueError):
                parse({"hashes.csv": (n + ",2," + "0"*32).encode()})

    def test_external_qt_environment_isolated(self):
        with patch.dict("os.environ", {"QT_QPA_PLATFORM":"offscreen", "QT_PLUGIN_PATH":"fake"}), \
                patch("subprocess.Popen") as popen:
            external_process(["manager.exe"])
            env = popen.call_args.kwargs["env"]
            self.assertNotIn("QT_QPA_PLATFORM", env)
            self.assertNotIn("QT_PLUGIN_PATH", env)

    def test_offline_instance(self):
        with patch.object(Manager, "instances", return_value=[{"index": "3", "is_android_started": False}]):
            with self.assertRaisesRegex(RuntimeError, "启动"):
                Manager.__new__(Manager).connect("3")

    def test_local_edit_after_preview_is_not_overwritten(self):
        d = self.device
        apply(d, plan(d, self.root))
        d.files["painting/ship"] = b"new version"
        preview = plan(d, self.root)
        self.ship.write_bytes(b"local edit")
        with self.assertRaisesRegex(RuntimeError, "本地文件"):
            apply(d, preview)
        self.assertEqual(self.ship.read_bytes(), b"local edit")

    def test_new_target_appearing_during_download_aborts_entire_batch(self):
        d = self.device
        preview = plan(d, self.root)
        face = self.root / "files/AssetBundles/paintingface/ship"
        def concurrent_write(message):
            if "复核" in message:
                face.parent.mkdir(parents=True)
                face.write_bytes(b"keep")
        with self.assertRaisesRegex(RuntimeError, "本地文件"):
            apply(d, preview, concurrent_write)
        self.assertFalse(self.ship.exists())
        self.assertEqual(face.read_bytes(), b"keep")
