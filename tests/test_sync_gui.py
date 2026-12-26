import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

from painting_restore.desktop import Worker, Window
from painting_restore.desktop_sync import SyncDialog, package_path
from test_sync import Device


class DesktopSyncTest(unittest.TestCase):
    def test_dialog_worker_and_rescan(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ, {"QT_QPA_PLATFORM":"offscreen"}):
            app = QApplication.instance() or QApplication([])
            root = Path(tmp).resolve()
            settings = QSettings(str(root/"test.ini"), QSettings.Format.IniFormat)
            with (patch("painting_restore.desktop_sync.QSettings", return_value=settings),
                  patch("painting_restore.desktop_sync.discover", return_value=""),
                  patch("painting_restore.desktop_sync.Manager") as manager,
                  patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.Yes)):
                manager.return_value.instances.return_value = [dict(index="2", name="test", is_android_started=True)]
                manager.return_value.connect.return_value = Device()
                w = Window()
                package = root / "game"
                d = SyncDialog(w, Worker, str(package))
                def wait():
                    end = time.monotonic() + 10
                    app.processEvents()
                    while d.worker and time.monotonic() < end:
                        time.sleep(.01)
                        app.processEvents()
                    self.assertIsNone(d.worker)
                wait()
                self.assertEqual(d.instances.currentData(), "2")
                self.assertTrue(d.full.isChecked())
                self.assertTrue(d.apk.isChecked())
                self.assertTrue(d.after_sync.isChecked())
                self.assertFalse(d.verify.isChecked())
                d.detect()
                wait()
                self.assertIn("painting/ship", d.rows)
                self.assertIn("cue/music", d.rows)
                self.assertIn("安装包/base.apk", d.rows)
                d.full.setChecked(False)
                self.assertFalse(d.apply_btn.isEnabled())
                d.detect()
                wait()
                self.assertNotIn("cue/music", d.rows)
                d.transfer()
                wait()
                self.assertEqual(d.synced, package)
                self.assertEqual(package_path(str(package/"files/AssetBundles")), package)
                self.assertTrue((package/"files/AssetBundles/painting/ship").is_file())
                w.close()
