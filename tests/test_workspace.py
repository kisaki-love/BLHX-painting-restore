from pathlib import Path
import os
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import QApplication

from painting_restore.desktop import Window


class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.settings = QSettings(str(self.temp / "test.ini"), QSettings.Format.IniFormat)
        settings = patch("painting_restore.settings.QSettings", return_value=self.settings)
        settings.start()
        self.addCleanup(settings.stop)
        self.window = Window()
        self.addCleanup(self.window.close)
        self.window.resize(1480, 900)
        self.window.show()
        self.app.processEvents()

    def test_mode_switch_preserves_filtered_selection_and_preview(self):
        w = self.window
        self.assertEqual(w.workspace.currentIndex(), 0)
        w.root = self.temp
        w.source_dirty = False
        w.asset_catalogs = {"painting": ("ship", "ship_2", "boat"), "live2d": ("model",)}
        with patch.object(w.canvas, "show_asset") as show, patch.object(w.thumbnails, "request"):
            w.enter("painting")
            w.search.setText("ship")
            w.filter_names()
            w.list.setCurrentItem(w.items["ship_2"])
            w.items["ship_2"].setCheckState(Qt.CheckState.Checked)
            count = show.call_count
            w.views.button(0).click()
            self.assertEqual(w.workspace.currentIndex(), 1)
            self.assertFalse(w.delegate.gallery)
            self.assertEqual(w.list.currentItem().text(), "ship_2")
            self.assertEqual(w.selection.chosen, {"ship_2"})
            self.assertEqual(show.call_count, count)
            w.enter("live2d")
            self.assertEqual(w.selection.chosen, set())
            w.enter("painting")
            w.views.button(1).click()
            self.assertTrue(w.delegate.gallery)
            self.assertEqual(w.selection.query, "ship")
            self.assertEqual(set(w.items), {"ship", "ship_2"})
            self.assertEqual(w.items["ship_2"].checkState(), Qt.CheckState.Checked)

    def test_large_ui_keeps_controls_reachable_and_theme_switches(self):
        w = self.window
        w.resize(820, 640)
        self.settings.setValue("scale", 200)
        self.settings.setValue("theme", "dark")
        w.refresh_theme()
        self.app.processEvents()
        self.assertTrue(w.property("dark"))
        self.assertGreater(w.scroller.horizontalScrollBar().maximum(), 0)
        self.assertGreater(w.scroller.verticalScrollBar().maximum(), 0)
        self.settings.setValue("scale", 100)
        self.settings.setValue("theme", "light")
        w.refresh_theme()
        self.app.processEvents()
        self.assertFalse(w.property("dark"))
        self.assertEqual(w.scroller.horizontalScrollBar().maximum(), 0)
