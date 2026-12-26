"""A single high resolution viewport, shared by the gallery and the workbench."""
from __future__ import annotations

from concurrent.futures import CancelledError, ThreadPoolExecutor
from pathlib import Path
from threading import Event

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (QBrush, QColor, QIcon, QImage, QPainter,
                           QPalette, QPixmap, QRadialGradient, QShortcut)
from PySide6.QtWidgets import (QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QLabel, QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget, QApplication)

from . import preview
from .desktop_style import px
from .fluent import icon


def _qimage(image):
    # QImage keeps its Python buffer alive. Avoid a second 196 MiB copy on 8k art.
    return QImage(image.tobytes(), image.width, image.height, image.width * 4,
                  QImage.Format.Format_RGBA8888)


def _button(symbol, tip, callback, text=""):
    b = QPushButton(icon(symbol), text, objectName="quiet")
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.clicked.connect(callback)
    return b


def _label(text, role="muted"):
    label = QLabel(text, objectName=role)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class Surface(QWidget):
    """Paint in device-independent coordinates; 1:1 means one physical display pixel."""
    expand = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(130, 95)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("画布，滚轮缩放、拖动平移、双击全屏")
        self.image = QImage()
        self.reduced = QImage()
        self.background = 0
        self.scale = None
        self.pan = QPointF()
        self.drag = None
        self.message = "选择资源以预览"
        self.dock = QFrame(self, objectName="dock")
        layout = QHBoxLayout(self.dock)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(1)
        self.fit_button = _button("fit", "适应窗口", self.fit, "适应窗口")
        self.actual_button = _button("zoom-in", "原始像素", self.actual, "1:1")
        self.actual_button.setIcon(QIcon())
        for b in (_button("minus", "缩小", lambda: self.zoom(.8)), self.fit_button,
                  _button("plus", "放大", lambda: self.zoom(1.25)), self.actual_button,
                  _button("expand", "切换全屏（双击 / Esc）", lambda: self.expand.emit())):
            layout.addWidget(b)
        self.dock.hide()

    def set_image(self, image, message="", reset=True, reduced=None):
        self.image, self.message = image, message
        self.reduced = reduced if reduced is not None else QImage()
        if reset:
            self.fit()
        self.dock.setVisible(not image.isNull())
        self.position_tools()
        self.update()

    def position_tools(self):
        self.actual_button.setVisible(self.width() >= px(self, 300))
        self.fit_button.setText(("适应窗口" if self.scale is None else f"{self.scale:.0%}")
                                if self.width() >= px(self, 350) else "")
        self.dock.adjustSize()
        self.dock.move(max(0, (self.width() - self.dock.width()) // 2),
                       self.height() - self.dock.height() - px(self, 10))

    def resizeEvent(self, event):
        self.position_tools()
        self.update()

    def fit(self):
        self.scale = None
        self.pan = QPointF()
        self.position_tools()
        self.update()

    def actual(self):
        self.scale = 1.
        self.pan = QPointF()
        self.position_tools()
        self.update()

    def _center(self):
        return QPointF(self.width() / 2, (self.height() - self.dock.height() - px(self, 12)) / 2)

    def _ratio(self):
        if self.scale is not None:
            return self.scale / self.devicePixelRatioF()
        return max(.001, min((self.width() - 24) / max(1, self.image.width()),
                              (2 * self._center().y() - 20) / max(1, self.image.height())))

    def zoom(self, factor, at=None):
        if self.image.isNull():
            return
        center = self._center()
        at = center if at is None else at
        ratio = self._ratio()
        self.scale = max(.005, min(32., factor * ratio * self.devicePixelRatioF()))
        self.pan = at - center - (at - center - self.pan) * (self._ratio() / ratio)
        self.position_tools()
        self.update()

    def wheelEvent(self, event):
        if not self.image.isNull():
            steps = event.angleDelta().y() / 120 or event.pixelDelta().y() / 60
            self.zoom(1.2 ** max(-5, min(5, steps)), event.position())
            event.accept()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            self.pan += event.position() - self.drag
            self.drag = event.position()
            self.update()

    def mouseReleaseEvent(self, event):
        self.drag = None
        self.unsetCursor()

    def mouseDoubleClickEvent(self, event):
        self.mouseReleaseEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self.image.isNull():
            self.expand.emit()

    def paintEvent(self, event):
        dark = self.palette().color(QPalette.ColorRole.Window).lightness() < 128
        with QPainter(self) as painter:
            if self.background == 0:
                tile = QPixmap(24, 24)
                tile.fill(QColor("#323a47" if dark else "#f8fafd"))
                with QPainter(tile) as tp:
                    for x in (0, 12):
                        tp.fillRect(x, x, 12, 12, QColor("#29313c" if dark else "#e5eaf0"))
                painter.fillRect(self.rect(), QBrush(tile))
            elif self.background == 3:
                wash = QRadialGradient(self.rect().center(), max(self.width(), self.height()) * .73)
                wash.setColorAt(0, QColor("#344051" if dark else "#ffffff"))
                wash.setColorAt(1, QColor("#19222f" if dark else "#dbe4ef"))
                painter.fillRect(self.rect(), wash)
            else:
                painter.fillRect(self.rect(), QColor("#ffffff" if self.background == 1 else "#141619"))
            if self.image.isNull():
                painter.setPen(QColor("#eef3fa" if self.background == 2 or
                                      (dark and self.background != 1) else "#435870"))
                painter.drawText(self.rect().adjusted(14, 8, -14, -8),
                                 Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
                return
            ratio = self._ratio()
            center = self._center() + self.pan
            w, h = self.image.width() * ratio, self.image.height() * ratio
            dpr = self.devicePixelRatioF()
            x, y = (round(coord * dpr) / dpr for coord in (center.x() - w / 2, center.y() - h / 2))
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, self.scale != 1)
            small = not self.reduced.isNull() and w * dpr <= self.reduced.width()
            painter.drawImage(QRectF(x, y, w, h), self.reduced if small else self.image)


class Canvas(QWidget):
    _ready = Signal(int, object, object, str)
    _saved = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="painting-canvas")
        self._epoch = 0
        self._stop = Event()
        self._closed = False
        self._saving = False
        self._pending = None
        self._ready.connect(self._receive)
        self._saved.connect(self._save_done)
        self._delay = QTimer(self, singleShot=True, interval=140)
        self._delay.timeout.connect(self._load)
        self._asset = self._model = self._fullscreen = None
        self._hidden = set()
        self._gallery = True
        self._expanded = False
        self._has_image = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.panel = QFrame(objectName="canvas")
        layout.addWidget(self.panel, 1)
        self.body = QVBoxLayout(self.panel)
        self.body.setContentsMargins(8, 5, 8, 6)
        self.body.setSpacing(5)
        top = QHBoxLayout()
        self.title = _label("预览", "assetHeading")
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        top.addWidget(self.title, 1)
        self.toggle = _button("layers", "显示或收起图层与表情", self.toggle_layers, "图层")
        self.toggle.setCheckable(True)
        top.addWidget(self.toggle)
        self.body.addLayout(top)
        self.surface = Surface()
        self.surface.expand.connect(self.fullscreen)
        self.body.addWidget(self.surface, 1)
        bottom = QHBoxLayout()
        self.status = _label("")
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.background = QComboBox()
        self.background.addItems(["透明棋盘格", "纯白", "纯黑", "雾白"])
        self.background.setAccessibleName("画布背景，另存时不包含背景")
        self.background.setCurrentIndex(3)
        self.background.currentIndexChanged.connect(self._set_background)
        self.surface.background = 3
        self.save = _button("save", "另存当前画面为透明 PNG", self.save_as)
        bottom.addWidget(self.status, 1)
        bottom.addWidget(self.background)
        bottom.addWidget(self.save)
        self.body.addLayout(bottom)

        self.controls = QFrame(objectName="controls")
        layout.addWidget(self.controls)
        side = QVBoxLayout(self.controls)
        side.setContentsMargins(12, 10, 12, 10)
        side.setSpacing(8)
        header = QHBoxLayout()
        header.addWidget(_label("预览设置", "sectionHeading"))
        header.addStretch()
        header.addWidget(_button("close", "关闭预览设置", self.toggle_layers))
        side.addLayout(header)
        self.faces = QComboBox()
        self.faces.setAccessibleName("切换表情")
        self.faces.currentIndexChanged.connect(self._face_changed)
        self.quick_faces = QComboBox()
        self.quick_faces.setAccessibleName("预览表情")
        self.quick_faces.currentIndexChanged.connect(self.faces.setCurrentIndex)
        bottom.insertWidget(1, self.quick_faces)
        side.addWidget(self.faces)
        row = QHBoxLayout()
        row.addWidget(_label("图层", "sectionHeading"))
        row.addStretch()
        row.addWidget(_button("reset", "恢复全部图层与默认表情", self.reset_layers, "恢复默认"))
        side.addLayout(row)
        self.layers = QListWidget()
        self.layers.setAccessibleName("从顶层到底层，点击切换可见性")
        self.layers.itemClicked.connect(self.toggle_layer)
        toggle = QShortcut(Qt.Key.Key_Space, self.layers)
        toggle.setContext(Qt.ShortcutContext.WidgetShortcut)
        toggle.activated.connect(lambda: self.toggle_layer(self.layers.currentItem()))
        self.layers.setMinimumHeight(40)
        self.layers.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        side.addWidget(self.layers, 1)
        self.side_save = _button("save", "另存当前画面", self.save_as, "导出当前画面")
        side.addWidget(self.side_save)
        self.controls.hide()
        self.refresh_style()
        self.clear()

    def refresh_style(self):
        self.controls.setFixedWidth(max(px(self, 205), self.controls.minimumSizeHint().width()))
        self.layers.setIconSize(QSize(px(self, 60), px(self, 32)))
        if self._model:
            self._layer_labels()
        self.surface.position_tools()
        self._arrange()

    def _set_background(self, index):
        self.surface.background = index
        self.surface.update()

    def set_gallery(self, gallery):
        if self._gallery != gallery:
            self._gallery = gallery
            self._expanded = bool(self._model and not gallery and not self._compact())
            self._side_auto = not gallery
            self.background.setCurrentIndex(3 if gallery else 0)
            self._arrange()

    def resizeEvent(self, event):
        if self._model and self._side_auto:
            self._expanded = not self._compact()
        self._arrange()

    def _compact(self):
        return self.width() < self.controls.width() + px(self, 330)

    def _arrange(self):
        self.controls.setVisible(self._expanded)
        self.panel.setVisible(not (self._compact() and self._expanded))
        self.toggle.setChecked(self._expanded)
        self.save.setVisible(not self._expanded)
        self.save.setText("导出当前画面" if self.width() > px(self, 550) and not self._expanded else "")
        self.quick_faces.setVisible(bool(not self._expanded and self._model and
                                         len(self._model.faces) > 1 and self.width() >= px(self, 445)))

    def toggle_layers(self):
        self._side_auto = False
        self._expanded = not self._expanded
        self._arrange()

    def _message(self, text):
        self.status.setText(text)
        self.status.setToolTip(text)

    def _cancel(self):
        self._epoch += 1
        self._stop.set()
        if self._pending:
            self._pending.cancel()
        self._stop = Event()
        self._delay.stop()

    def clear(self):
        self._cancel()
        self._asset = self._model = None
        self._has_image = False
        self.layers.clear()
        self.faces.clear()
        self.quick_faces.clear()
        self.title.setText("资源预览")
        self.toggle.setEnabled(False)
        self.save.setEnabled(False)
        self.side_save.setEnabled(False)
        self._expanded = False
        self._side_auto = not self._gallery
        self._arrange()
        self._message("双击画面可全屏")
        self.surface.set_image(QImage(), "选择左侧资源查看预览")

    def show_asset(self, root, kind, name):
        key = (Path(root), kind, name)
        if self._closed or key == self._asset:
            return
        self.clear()
        self._asset = key
        self.title.setText(name)
        self.title.setToolTip(name)
        self._message("正在还原高清立绘…" if kind == "painting" else "正在读取预览…")
        self.surface.set_image(QImage(), self.status.text())
        if kind == "painting":
            self._delay.start()

    def show_thumb(self, image):
        if not self._asset or self._has_image or self._closed:
            return
        if image.isNull():
            if self._asset[1] != "painting":
                self.surface.set_image(QImage(), "缺少缩略图，请补放同版本的原始 APK")
                self._message("暂无预览")
            return
        self.surface.set_image(image)
        if self._asset[1] != "painting":
            self._message(f"预览 · {image.width()} × {image.height()}")

    def _submit(self, action):
        self._cancel()
        epoch = self._epoch
        stopped = self._stop.is_set

        def work():
            try:
                model, image = action(stopped)
                if not stopped():
                    self._ready.emit(epoch, model, image, "")
            except CancelledError:
                pass
            except Exception as error:
                if not stopped():
                    self._ready.emit(epoch, None, None, str(error) or type(error).__name__)

        self._pending = self._pool.submit(work)

    def _load(self):
        root, _, name = self._asset
        def initial(stopped):
            model = preview.load(root, name, stopped)
            return model, _render(model, (), 0, stopped)
        self._submit(initial)

    def _receive(self, epoch, model, image, error):
        if epoch != self._epoch or self._closed:
            return
        if error:
            self._message(error)
            if self.surface.image.isNull():
                self.surface.set_image(QImage(), error)
            return
        if self._model is not model:
            self._model = model
            self._hidden.clear()
            self._expanded = not self._gallery and not self._compact()
            self.toggle.setEnabled(True)
            self.faces.blockSignals(True)
            self.faces.clear()
            self.faces.addItems(model.faces)
            self.faces.blockSignals(False)
            self.quick_faces.blockSignals(True)
            self.quick_faces.addItems(model.faces)
            self.quick_faces.blockSignals(False)
            self.faces.setEnabled(len(model.faces) > 1)
            self.layers.clear()
            for index in reversed(range(len(model.layers))):
                item = QListWidgetItem(model.layers[index])
                item.setData(Qt.ItemDataRole.UserRole, index)
                item.setToolTip(model.layers[index] + "\n点击切换显隐，Ctrl + 点击单独查看")
                self.layers.addItem(item)
            self._layer_labels()
            self._arrange()
        self.surface.set_image(image[0], reset=not self._has_image, reduced=image[1])
        self._has_image = True
        self._message(" · ".join(model.issues) or f"{image[0].width()} × {image[0].height()} px")
        self._update_save()

    def _layer_labels(self):
        for i in range(self.layers.count()):
            item = self.layers.item(i)
            index = item.data(Qt.ItemDataRole.UserRole)
            visible = index not in self._hidden
            dpr = self.devicePixelRatioF()
            size = self.layers.iconSize()
            plate = QPixmap(size * dpr)
            plate.setDevicePixelRatio(dpr)
            plate.fill(Qt.GlobalColor.transparent)
            with QPainter(plate) as painter, self._model.thumbnail(index) as thumb:
                eye = px(self, 17)
                icon("eye" if visible else "eye-off").paint(painter, 0, (size.height()-eye)//2, eye, eye)
                image = _qimage(thumb)
                if not visible:
                    painter.setOpacity(.38)
                factor = size.height() / max(image.width(), image.height())
                width, height = image.width() * factor, image.height() * factor
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(QRectF(size.width() - (size.height() + width)/2,
                                         (size.height() - height)/2, width, height), image)
            item.setIcon(QIcon(plate))
            item.setSizeHint(QSize(0, size.height() + px(self, 12)))
            item.setData(Qt.ItemDataRole.AccessibleDescriptionRole, "显示" if visible else "隐藏")
            item.setForeground(self.palette().color(QPalette.ColorRole.Text if visible
                                                    else QPalette.ColorRole.PlaceholderText))

    def toggle_layer(self, item):
        if item is None:
            return
        index = item.data(Qt.ItemDataRole.UserRole)
        if QApplication.keyboardModifiers() & Qt.KeyboardModifier.ControlModifier:
            solo = set(range(len(self._model.layers))) - {index}
            self._hidden = set() if self._hidden == solo else solo
        else:
            self._hidden.symmetric_difference_update({index})
        self._layer_labels()
        self._compose()

    def _face_changed(self, index):
        if index < 0 or not self._model:
            return
        self.quick_faces.setCurrentIndex(index)
        layer = self._model.face_layer
        if layer in self._hidden:
            self._hidden.remove(layer)
            self._layer_labels()
        self._compose()

    def reset_layers(self):
        self._hidden.clear()
        self.faces.blockSignals(True)
        self.faces.setCurrentIndex(0)
        self.quick_faces.setCurrentIndex(0)
        self.faces.blockSignals(False)
        self._layer_labels()
        self._compose()

    def _compose(self):
        model, hidden, face = self._model, frozenset(self._hidden), self.faces.currentIndex()
        self.save.setEnabled(False)
        self.side_save.setEnabled(False)
        self._message("正在合成…")
        self._submit(lambda stop: (model, _render(model, hidden, face, stop)))

    def _update_save(self):
        ready = bool(self._model and not self._saving and len(self._hidden) < len(self._model.layers))
        self.save.setEnabled(ready)
        self.side_save.setEnabled(ready)

    def save_as(self):
        if not self._model or self._saving:
            return
        model, hidden, face = self._model, frozenset(self._hidden), self.faces.currentIndex()
        path, _ = QFileDialog.getSaveFileName(self, "另存当前画面", self._asset[2] + "_custom.png",
                                              "透明 PNG (*.png)", options=QFileDialog.Option.DontConfirmOverwrite)
        if not path:
            return
        target = Path(path)
        if not target.suffix:
            target = target.with_suffix(".png")
        self._saving = True
        self._update_save()
        self._message("正在另存…")

        def write():
            try:
                model.save(target, hidden, face)
                error = ""
            except FileExistsError:
                error = "文件已存在，请使用其他文件名。"
            except Exception as exc:
                error = str(exc) or type(exc).__name__
            self._saved.emit(str(target), error)

        self._pool.submit(write)

    def _save_done(self, path, error):
        if self._closed:
            return
        self._saving = False
        self._update_save()
        if error:
            QMessageBox.warning(self, "无法另存", error)
        else:
            self._message(f"已另存 · {Path(path).name}")

    def fullscreen(self):
        if self._fullscreen:
            self._fullscreen.reject()
            return
        dialog = self._fullscreen = QDialog(self)
        dialog.setWindowTitle(self.title.text())
        dialog.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.surface)
        dialog.finished.connect(self._restore)
        dialog.showFullScreen()

    def _restore(self):
        dialog = self._fullscreen
        self._fullscreen = None
        self.body.insertWidget(1, self.surface, 1)
        self.surface.show()
        dialog.deleteLater()

    def shutdown(self):
        if not self._closed:
            self._closed = True
            self._cancel()
            if self._fullscreen:
                self._fullscreen.reject()
            self._pool.shutdown(wait=True, cancel_futures=False)


def _render(model, hidden, face, stopped):
    with model.render(hidden, face, stopped) as image:
        if stopped():
            raise CancelledError()
        original = _qimage(image)
    # Downsampling directly from a large atlas during paint can cause line shimmer.
    # Keep a single smooth overview of the current image (at most 9 MiB).
    reduced = None
    if max(original.width(), original.height()) > 1536 and not stopped():
        reduced = original.scaled(1536, 1536, Qt.AspectRatioMode.KeepAspectRatio,
                                  Qt.TransformationMode.SmoothTransformation)
    return original, reduced
