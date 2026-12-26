"""Canvas state and rendering contract, with fully synthetic layers and no game files."""
from pathlib import Path
import os
import tempfile
from threading import Event
import time
import unittest
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import Qt, QPoint
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton

from painting_restore.canvas import Canvas


class Model:
    layers = ["body", "face"]
    faces = ["默认表情", "表情 1"]
    face_layer = 1
    issues = []

    def thumbnail(self, index):
        return Image.new("RGBA", (16, 16), "red")

    def render(self, hidden, face, stopped=lambda: False):
        color = "blue" if 1 in hidden else "green" if face else "red"
        return Image.new("RGBA", (128, 64), color)

    def save(self, path, hidden, face):
        self.render(hidden, face).save(path)


class CanvasTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            self.app = QApplication.instance() or QApplication([])
        self.view = Canvas()
        self.addCleanup(self.view.close)
        self.addCleanup(self.view.shutdown)
        self.view.resize(810, 550)
        self.view.show()
        self.app.processEvents()

    def wait(self, condition):
        end = time.monotonic() + 5
        while not condition() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(condition())

    def test_fullscreen_zoom_pan_and_fit(self):
        v = self.view
        v.show_asset(Path("assets"), "live2d", "test")
        v.show_thumb(QImage(64, 64, QImage.Format.Format_RGB32))
        s = v.surface
        s.actual()
        self.assertEqual(s._ratio(), 1 / s.devicePixelRatioF())
        s.zoom(1.25)
        self.assertAlmostEqual(s.scale, 1.25)
        QTest.mousePress(s, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
        QTest.mouseMove(s, QPoint(70, 80))
        QTest.mouseRelease(s, Qt.MouseButton.LeftButton, pos=QPoint(70, 80))
        self.assertEqual(s.pan.toPoint(), QPoint(30, 40))
        s.fit()
        self.assertTrue(s.pan.isNull())
        s.dock.findChildren(QPushButton)[-1].click()
        self.assertTrue(v._fullscreen.isFullScreen())
        QTest.keyClick(v._fullscreen, Qt.Key.Key_Escape)
        self.assertIsNone(v._fullscreen)
        self.assertIs(s.parentWidget(), v.panel)

    def test_superseded_selection_and_thumbnail(self):
        v = self.view
        entered, release = Event(), Event()
        def load(root, name, stopped):
            if name == "first":
                entered.set()
                release.wait(2)
            model = Model()
            model.name = name
            return model
        with patch("painting_restore.preview.load", side_effect=load):
            v.show_asset(".", "painting", "first")
            self.wait(entered.is_set)
            v.show_asset(".", "painting", "second")
            release.set()
            self.wait(lambda: v._has_image)
            self.assertEqual(v._model.name, "second")
            v.show_thumb(QImage(32, 32, QImage.Format.Format_RGB32))
            self.assertEqual(v.surface.image.width(), 128)
            v.clear()
            self.assertTrue(v.surface.image.isNull())

    def test_layer_visibility_expression_reset_and_save(self):
        v = self.view
        v.set_gallery(False)
        with patch("painting_restore.preview.load", return_value=Model()):
            v.show_asset(".", "painting", "test")
            self.wait(lambda: v.save.isEnabled())
        self.assertTrue(v.controls.isVisible())
        v.set_gallery(True)
        self.assertFalse(v.controls.isVisible())
        v.quick_faces.setCurrentIndex(1)
        self.assertEqual(v.faces.currentIndex(), 1)
        v.set_gallery(False)
        self.assertTrue(v.controls.isVisible())
        self.wait(lambda: v.save.isEnabled())
        self.assertEqual(v.surface.image.pixelColor(0, 0).name(), "#008000")
        v.toggle_layer(v.layers.item(0))
        self.wait(lambda: v.save.isEnabled())
        self.assertEqual(v.surface.image.pixelColor(0, 0).name(), "#0000ff")
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "custom.png"
            with patch("painting_restore.canvas.QFileDialog.getSaveFileName", return_value=(str(file), "")):
                v.save_as()
                self.wait(lambda: not v._saving)
            with Image.open(file) as image:
                self.assertEqual(image.getpixel((0, 0)), (0, 0, 255, 255))
        v.reset_layers()
        self.wait(lambda: v.save.isEnabled())
        self.assertEqual(v.surface.image.pixelColor(0, 0).name(), "#ff0000")
        self.assertFalse(v._hidden)
        v.resize(286, 484)
        self.app.processEvents()
        self.assertTrue(v.panel.isVisible())
        v.toggle_layers()
        self.assertFalse(v.panel.isVisible())
        v.toggle_layers()
        self.assertTrue(v.panel.isVisible())
