"""Original line symbols and the sailboat mark for the desktop app and Windows EXEs."""
from functools import lru_cache
from pathlib import Path
import struct

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QTemporaryDir
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


_LOGO = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
<defs>
 <linearGradient id="plate" x1="0" y1="0" x2=".8" y2="1">
  <stop stop-color="#40c7ff"/><stop offset=".52" stop-color="#127cf0"/>
  <stop offset="1" stop-color="#0343b5"/>
 </linearGradient>
 <linearGradient id="wake" x1="0" y1="0" x2="1" y2=".2">
  <stop stop-color="#efffff"/><stop offset="1" stop-color="#77e7ff"/>
 </linearGradient>
</defs>
<rect x="1" y="1" width="46" height="46" rx="13" fill="url(#plate)"/>
<path d="M7 30Q14 25 22 27L27 6Z" fill="white"/>
<path d="M25 27L28 12Q35 21 37 29Q31 30 25 27Z" fill="#d9f8ff"/>
<path d="M5 35Q14 26 25 31Q34 35 43 29Q38 39 26 37Q14 32 5 35Z" fill="url(#wake)"/>
</svg>"""

_PATHS = {
    "gallery": "M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1z"
               "M15 3h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1V4q0-1 1-1z"
               "M4 14h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1v-5q0-1 1-1z"
               "M15 14h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1v-5q0-1 1-1z",
    "work": "M3 5h2m4 0h12M3 12h2m4 0h12M3 19h2m4 0h12",
    "folder": "M2 7q0-2 2-2h5l2 2h9q2 0 2 2v9q0 2-2 2H4q-2 0-2-2zM2 10h20",
    "sync": "M9 2h7q2 0 2 2v6M16 22H8q-2 0-2-2v-5M6 9V4q0-2 2-2h2M11 19h2"
            "M3 11h10l-3-3M21 14H11l3 3M18 17v3q0 2-2 2",
    "update": "M3 10a9 9 0 0 1 16-4l2 3m0-6v6h-6M21 14a9 9 0 0 1-16 4l-2-3m0 6v-6h6",
    "settings": "M10 2h4l1 2.6 2.5 1.5 2.7-.4 2 3.5-1.8 2v2l1.6 2-2 3.4-2.8-.6-2.3 1.4L14 22h-4"
                "l-1-2.6-2.5-1.5-2.7.4-2-3.5 1.8-2v-2L2 8.8l2-3.4 2.8.6 2.3-1.4z"
                "M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
    "painting": "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2zM3 17l6-6 5 5 3-3 4 4"
                "M16.5 8.5a1.5 1.5 0 1 1-3 0 1.5 1.5 0 1 1 3 0",
    "spine": "M6 5q0-2 1.8-1l12 7q1.8 1 0 2l-12 7Q6 21 6 19Z",
    "live2d": "M12 2l9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 12v10M8 4.5l9 5",
    "background": "M2 5h20v14H2zM2 9h20M2 15h20M7 5v4m5-4v4m5-4v4M7 15v4m5-4v4m5-4v4",
    "startup": "M3 5q0-2 2-2h14q2 0 2 2v10q0 2-2 2H5q-2 0-2-2zM12 17v4M8 21h8M9 10h6m-3-3 3 3-3 3",
    "queue": "M3 5h17M3 11h6M3 17h5M22 16a5 5 0 1 1-10 0 5 5 0 1 1 10 0M17 13.5V16l1.8 1.2",
    "history": "M3 5v6h6M3 11a9 9 0 1 1 2 7M12 7v5l4 2",
    "export": "M12 3v12m-5-5 5 5 5-5M3 15v4q0 2 2 2h14q2 0 2-2v-4",
    "layers": "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
    "search": "M17.5 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5.5 5.5",
    "check": "M4 12l5 5L20 6",
    "plus": "M4 12h16M12 4v16",
    "minus": "M4 12h16",
    "fit": "M9 3v6H3M15 3v6h6M9 21v-6H3m12 6v-6h6",
    "expand": "M3 9V3h6M15 3h6v6M3 15v6h6M15 21h6v-6",
    "eye": "M2 12Q12-3 22 12Q12 27 2 12zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
    "eye-off": "M2 2l20 20M3 10l-1 2q5 8 13 6M8 6q8-3 14 6l-3 4M9 9a4 4 0 0 0 6 6",
    "reset": "M4 4v6h6M4 10a8.5 8.5 0 1 1 1 7",
    "save": "M3 3h14l4 4v14H3zM7 3v6h9V3M7 21v-8h10v8",
    "close": "M5 5l14 14M5 19L19 5",
    "left": "M15 5l-7 7 7 7",
    "right": "M9 5l7 7-7 7",
    "down": "M5 9l7 7 7-7",
    "up": "M5 15l7-7 7 7",
    "display": "M2 4h20v14H2zM8 21h8M12 18v3",
    "theme": "M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18M12 3v18M15 6v12M18 9v6",
    "sort": "M7 20V4L3 8M7 4l4 4M17 4v16l4-4M17 20l-4-4",
    "filter": "M3 5h18M6 12h12M9 19h6",
    "help": "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M9 9a3 3 0 1 1 5 2l-2 2v1M12 17v.1",
    "sliders": "M3 6h3m5 0h10M3 18h10m5 0h3M6 4h5v4H6zM13 16h5v4h-5z",
    "selected": "M4 3h16q1 0 1 1v16q0 1-1 1H4q-1 0-1-1V4q0-1 1-1zM7 12l3 3 7-7",
}
_ALIASES = {"refresh": "update", "play": "spine", "retry": "reset", "download": "export",
            "fullscreen": "expand", "restore": "fit", "zoom-in": "plus", "zoom-out": "minus",
            "grid": "gallery", "list": "work", "image": "painting", "monitor": "display",
            "palette": "theme", "mumu": "sync", "gear": "settings", "back": "left",
            "local": "update", "preferences": "sliders", "info": "help", "open": "folder"}


def _render(svg, size):
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    with QPainter(image) as painter:
        QSvgRenderer(QByteArray(svg)).render(painter)
    return image


def write_ico(path):
    """Build a multi-resolution ICO without a display or an extra binary in Git."""
    images = []
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        data = QBuffer()
        data.open(QIODevice.OpenModeFlag.WriteOnly)
        if not _render(_LOGO, size).save(data, "PNG"):
            raise RuntimeError("应用图标生成失败")
        images.append((size, bytes(data.data())))
    with path.open("wb") as stream:
        stream.write(struct.pack("<HHH", 0, 1, len(images)))
        offset = 6 + 16 * len(images)
        for size, data in images:
            stream.write(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset))
            offset += len(data)
        for _, data in images:
            stream.write(data)


@lru_cache(maxsize=160)
def _make(name, tint, active):
    result = QIcon()
    if name == "logo":
        for size in (16, 20, 24, 32, 40, 48, 64, 80, 96, 128, 256):
            result.addPixmap(QPixmap.fromImage(_render(_LOGO, size)))
        return result
    path = _PATHS.get(name, _PATHS["work"])
    for color, state in ((tint, QIcon.State.Off), (active, QIcon.State.On)):
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
               f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.8" '
               'stroke-linejoin="round" stroke-linecap="round"/></svg>').encode()
        for size in (16, 18, 20, 22, 24, 26, 28, 30, 32, 36, 40, 44, 48, 64, 80):
            result.addPixmap(QPixmap.fromImage(_render(svg, size)), QIcon.Mode.Normal, state)
    return result


_names = {}
_ink, _accent = "#365476", "#0064cc"


@lru_cache(maxsize=1)
def _svg_dir():
    return QTemporaryDir()


@lru_cache(maxsize=8)
def style_image(name, tint):
    """QSS requires file-backed icons. Share a private auto-cleaned directory."""
    temp = _svg_dir()
    if not temp.isValid():
        return None
    path = Path(temp.filePath(f"{name}-{tint[1:]}.svg"))
    try:
        path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24">'
            f'<path d="{_PATHS[name]}" stroke="{tint}" fill="none" stroke-width="2.4" '
            'stroke-linecap="round" stroke-linejoin="round"/></svg>', encoding="utf-8")
    except OSError:
        return None
    return f'url("{path.as_posix()}")'


def icon(name, color=None):
    """Return a DPI-aware icon, retaining its identity for light/dark recoloring."""
    result = _make(_ALIASES.get(name, name), color or _ink, color or _accent)
    _names[result.cacheKey()] = (name, color)
    return QIcon(result)


def recolor(window, ink, accent):
    from PySide6.QtWidgets import QAbstractButton
    global _ink, _accent
    _ink, _accent = ink, accent
    for button in window.findChildren(QAbstractButton):
        key = _names.get(button.icon().cacheKey())
        if key:
            name, color = key
            button.setIcon(icon(name, "#ffffff" if button.objectName() == "primary" else color))
