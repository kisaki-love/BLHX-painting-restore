"""Painting gallery and compact list share one model and independent check marks."""

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from .desktop_style import DARK, LIGHT


NAME = int(Qt.ItemDataRole.UserRole)
IMAGE, STATUS, TITLE = NAME + 1, NAME + 2, NAME + 3
_TINTS = ("#c8e2fc", "#dcd9f3", "#f5dedb", "#dbe8fa", "#e5e0f7", "#f6e8d6", "#cfddee", "#d6e9ef")


def _rounded(rect, radius):
    path = QPainterPath()
    path.addRoundedRect(rect, radius, radius)
    return path


def _art(painter, rect, image, name, dark, scale):
    """Crop portrait thumbnails near their top; keep landscape backgrounds centered."""
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0, QColor("#32475e" if dark else _TINTS[sum(map(ord, name)) % len(_TINTS)]))
    gradient.setColorAt(1, QColor("#212f41" if dark else "#f6faff"))
    painter.fillRect(rect, gradient)
    if isinstance(image, QImage) and not image.isNull():
        factor = min(image.width() / rect.width(), image.height() / rect.height())
        width, height = rect.width() * factor, rect.height() * factor
        top = (image.height() - height) * (0.15 if image.height() > image.width() else 0.5)
        painter.drawImage(rect, image, QRectF((image.width() - width) / 2, top, width, height))
        return

    painter.save()
    painter.translate(rect.center())
    size = min(scale * 40, rect.width() * .55, rect.height() * .55)
    painter.scale(size / 32, size / 32)
    painter.setPen(QPen(QColor("#a5c4e1" if dark else "#7893b2"), 1.6))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(QRectF(-14, -11, 28, 22), 4, 4)
    painter.drawEllipse(QPointF(-6, -4), 2, 2)
    painter.drawPolyline([QPointF(-13, 8), QPointF(-6, 2), QPointF(-2, 5),
                          QPointF(5, -3), QPointF(14, 6)])
    painter.restore()


def _text(painter, rect, value, color):
    if rect.width() > 0:
        painter.setPen(QColor(color))
        value = painter.fontMetrics().elidedText(value, Qt.TextElideMode.ElideRight, int(rect.width()))
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, value)


class CardDelegate(QStyledItemDelegate):
    def __init__(self, list_widget):
        super().__init__(list_widget)
        self.view = list_widget
        self.gallery = True
        self.row_height = 64
        self.view.setMouseTracking(True)

    def sizeHint(self, option, index):
        if not self.gallery:
            return QSize(1, self.row_height)
        grid = self.view.gridSize()
        if grid.width() > 0 and grid.height() > 0:
            return grid
        return index.data(Qt.ItemDataRole.SizeHintRole) or QSize(150, 188)

    def _scale(self):
        return float(self.view.window().property("uiScale") or 1)

    def _check_rect(self, rect, scale):
        side = round(19 * scale)
        if self.gallery:
            return QRectF(rect.right() - round(15 * scale) - side, rect.top() + round(14 * scale),
                          side, side)
        return QRectF(rect.x() + round(9 * scale), rect.y() + (rect.height() - side) // 2, side, side)

    def editorEvent(self, event, model, option, index):
        if not (index.flags() & Qt.ItemFlag.ItemIsEnabled and index.flags() & Qt.ItemFlag.ItemIsUserCheckable):
            return False
        kind = event.type()
        if kind == QEvent.Type.KeyPress:
            if event.key() not in (Qt.Key.Key_Space, Qt.Key.Key_Select) or event.isAutoRepeat():
                return False
        elif kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease,
                      QEvent.Type.MouseButtonDblClick):
            if event.button() != Qt.MouseButton.LeftButton:
                return False
            box = self._check_rect(option.rect, self._scale()).adjusted(-4, -4, 4, 4)
            if not box.contains(event.position()):
                return False
            if kind != QEvent.Type.MouseButtonRelease:
                return True
        else:
            return False
        role = Qt.ItemDataRole.CheckStateRole
        checked = index.data(role) in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
        return model.setData(index, Qt.CheckState.Unchecked if checked else Qt.CheckState.Checked, role)

    def paint(self, painter, option, index):
        painter.save()
        try:
            self._draw(painter, option, index)
        finally:
            painter.restore()

    def _draw(self, painter, option, index):
        scale = self._scale()
        dark = option.palette.base().color().lightness() < 128
        colors = DARK if dark else LIGHT
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        name = index.data(NAME) or index.data(Qt.ItemDataRole.DisplayRole) or ""
        title = index.data(TITLE) or name
        image = index.data(IMAGE)
        status = index.data(STATUS) or ""
        checked = index.data(Qt.ItemDataRole.CheckStateRole) in (Qt.CheckState.Checked, Qt.CheckState.Checked.value)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.setClipRect(option.rect)
        box = self._check_rect(option.rect, scale)
        font = QFont(option.font)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        ink = colors["accent" if selected else "ink"]

        if self.gallery:
            pad = round(5 * scale)
            rect = QRectF(option.rect).adjusted(pad, pad, -pad, -pad)
            radius = 12 * scale
            if rect.width() < 10 or rect.height() < 10:
                return
            path = _rounded(rect, radius)
            painter.fillPath(path.translated(0, 2 * scale), QColor(18, 46, 77, 18))
            painter.fillPath(path, QColor(colors["wash" if selected else "hover" if hover else "paper"]))
            caption = max(round(38 * scale), painter.fontMetrics().height() + round(10 * scale))
            art = rect.adjusted(0, 0, 0, -caption)
            if art.height() > 0:
                painter.save()
                painter.setClipPath(path, Qt.ClipOperation.IntersectClip)
                _art(painter, art, image, name, dark, scale)
                painter.restore()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            edge = colors["blue" if selected else "accent" if hover else "line"]
            painter.setPen(QPen(QColor(edge), (2 if selected else 1) * scale))
            painter.drawPath(path)
            _text(painter, QRectF(rect.x() + 10 * scale, art.bottom(), rect.width() - 20 * scale, caption),
                  title, ink)
        else:
            row = QRectF(option.rect).adjusted(1, 1, -1, -1)
            if selected or hover:
                painter.fillPath(_rounded(row, scale * 9), QColor(colors["wash" if selected else "hover"]))
            else:
                painter.fillRect(QRectF(row.x(), row.bottom(), row.width(), 1), QColor(colors["line"]))
            side = min(row.height() - 8, round(46 * scale))
            art = QRectF(box.right() + 10 * scale, row.center().y() - side / 2, side, side)
            painter.save()
            painter.setClipPath(_rounded(art, 8 * scale), Qt.ClipOperation.IntersectClip)
            _art(painter, art, image, name, dark, scale)
            painter.restore()
            area = row.adjusted(art.right() - row.left() + 10 * scale, 0, -9 * scale, 0)
            small = QFont(option.font)
            if small.pixelSize() > 0:
                small.setPixelSize(max(12, round(small.pixelSize() * .90)))
            else:
                small.setPointSizeF(max(9, small.pointSizeF() * .90))
            painter.setFont(small)
            fm = painter.fontMetrics()
            if status and area.width() >= fm.horizontalAdvance(status) + 100 * scale:
                width = fm.horizontalAdvance(status) + 14 * scale
                height = fm.height() + 5 * scale
                tag = QRectF(area.right() - width, area.center().y() - height / 2, width, height)
                if status in ("已导出", "成功", "已是最新"):
                    painter.fillPath(_rounded(tag, 6 * scale), QColor("#163c38" if dark else "#def6ec"))
                    color = colors["ok"]
                else:
                    color = colors["muted"]
                _text(painter, tag.adjusted(7 * scale, 0, 0, 0), status, color)
                area.setRight(tag.left() - 6 * scale)
            if title != name and area.height() >= fm.height() + option.fontMetrics.height():
                middle = area.center().y()
                _text(painter, area.adjusted(0, middle - area.y(), 0, 0), name, colors["muted"])
                area.setBottom(middle)
            painter.setFont(font)
            _text(painter, area, title, ink)

        painter.setBrush(QColor(colors["blue"] if checked else colors["paper"]))
        painter.setPen(QPen(QColor("#ffffff" if checked and self.gallery else
                                   colors["blue"] if checked else "#93a9c2"), scale))
        painter.drawRoundedRect(box, 5 * scale, 5 * scale)
        if checked:
            painter.setPen(QPen(QColor("#ffffff"), 2 * scale, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline([QPointF(box.x() + box.width() * x, box.y() + box.height() * y)
                                  for x, y in ((.24, .5), (.44, .70), (.78, .31))])
