import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from painting_restore.settings import SettingsDialog, DEFAULTS, preferences


class SettingsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = QSettings(str(Path(folder.name) / "prefs.ini"), QSettings.Format.IniFormat)
        override = patch("painting_restore.settings.QSettings", return_value=self.store)
        override.start()
        self.addCleanup(override.stop)

    def test_defaults_and_validation(self):
        self.assertEqual(preferences(), DEFAULTS)
        self.store.setValue("scale", "not a number")
        self.store.setValue("textSize", 0)
        self.store.setValue("theme", "unsupported")
        self.store.setValue("fullSync", "false")
        self.assertEqual(preferences(), {**DEFAULTS, "fullSync": False})

    def test_preferences_persist_only_after_save(self):
        dialog = SettingsDialog()
        self.assertEqual(set(dialog.fields), set(DEFAULTS))
        dialog.buttons.button(1).click()
        self.assertEqual(dialog.pages.currentIndex(), 1)
        dialog.fields["output"].setText('  "导出目录"  ')
        dialog.fields["verify"].setChecked(True)
        dialog.fields["theme"].setCurrentIndex(dialog.fields["theme"].findData("dark"))
        dialog.fields["scale"].setCurrentIndex(dialog.fields["scale"].findData(125))
        dialog.fields["textSize"].setCurrentIndex(dialog.fields["textSize"].findData(110))
        self.assertEqual(preferences(), DEFAULTS)
        dialog.accept()
        self.assertEqual(dialog.changed, {"output", "verify", "theme", "scale", "textSize"})
        self.assertEqual(preferences(), {**DEFAULTS, "output": "导出目录", "verify": True,
                                         "theme": "dark", "scale": 125, "textSize": 110})

    def test_reset_then_cancel_does_not_erase_preferences(self):
        self.store.setValue("source", "素材")
        self.store.setValue("anotherSetting", "keep")
        first = SettingsDialog()
        first.reset_button.click()
        self.assertEqual(first.fields["source"].text(), "")
        first.reject()
        self.assertEqual(preferences()["source"], "素材")
        second = SettingsDialog()
        second.reset_button.click()
        second.accept()
        self.assertEqual(preferences(), DEFAULTS)
        self.assertEqual(self.store.value("anotherSetting"), "keep")
