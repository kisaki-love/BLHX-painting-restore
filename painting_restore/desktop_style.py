"""Fluent desktop surfaces. All dimensions are logical pixels (Qt scales for DPI)."""
import os
import sys
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette

from .fluent import recolor, style_image
from .settings import preferences


LIGHT = {
    "paper": "#ffffff", "side": "#eef3fa", "input": "#f5f8fc", "ink": "#142c47",
    "muted": "#4a6078", "line": "#d8e2ec", "blue": "#0868d0", "blue_hover": "#0059b7",
    "accent": "#0059b7", "wash": "#e6f1ff", "hover": "#eef5fd", "ok": "#087050",
    "error": "#b42138", "disabled": "#65798d", "rim": "#ffffff", "segment": "#dfe9f4",
    "icon": "#365476", "start": "#e4eef9", "middle": "#f5f8fc", "end": "#dce6f2",
    "top": "rgba(255,255,255,241)", "bottom": "rgba(250,252,255,200)",
}
DARK = {
    "paper": "#202934", "side": "#19222f", "input": "#151f2b", "ink": "#f1f6ff",
    "muted": "#b8c9df", "line": "#38475c", "blue": "#126bd1", "blue_hover": "#0060bf",
    "accent": "#96c6ff", "wash": "#213e60", "hover": "#2c394c", "ok": "#77e2c1",
    "error": "#ffa2ac", "disabled": "#91a1b6", "rim": "#425064", "segment": "#101b28",
    "icon": "#c2d7f3", "start": "#161f2c", "middle": "#203044", "end": "#101c2d",
    "top": "rgba(36,47,62,248)", "bottom": "rgba(28,38,51,215)",
}


STYLE = Template("""
QWidget {
    color:$ink; font-family:"Microsoft YaHei UI","Noto Sans SC","Segoe UI"; font-size:${body}px;
    selection-background-color:$blue; selection-color:white;
}
QWidget#workbench, QDialog {
    background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 $start,stop:0.58 $middle,stop:1 $end);
}
QFrame#header, QFrame#navigation, QScrollArea, QScrollArea > QWidget > QWidget {
    border:none; background:transparent;
}
QFrame#panel, QFrame#library, QFrame#inspector, QFrame#canvas, QFrame#controls, QFrame#dock,
QFrame#commandBar, QFrame#queue, QFrame#sourceBar {
    border:1px solid $line; border-top-color:$rim; border-left-color:$rim; border-radius:${panel}px;
    background:qlineargradient(x1:0,y1:0,x2:0.55,y2:1,stop:0 $top,stop:1 $bottom);
}
QFrame#sourceBar, QFrame#dock, QFrame#commandBar { border-radius:${card}px; }
QFrame#segment { background:$segment; border-radius:${card}px; border:1px solid $line; }
QFrame#card, QFrame#queueDetailPane {
    background:$paper; border:1px solid $line; border-top-color:$rim; border-radius:${card}px;
}
QLabel { background:transparent; border:none; }
QLabel#brand { font-size:${brand}px; font-weight:700; }
QLabel#pageHeading { font-size:${heading}px; font-weight:700; }
QLabel#sectionHeading { font-size:${section}px; font-weight:600; }
QFrame#navigation QLabel#sectionHeading { color:$muted; font-size:${small}px; padding-left:${thin}px; }
QFrame#navigation QLabel#muted { padding-left:${thin}px; }
QLabel#assetHeading { font-size:${title}px; font-weight:700; }
QLabel#muted { color:$muted; font-size:${small}px; }
QLabel#ready { color:$ok; font-size:${small}px; font-weight:600; }
QLabel#error { color:$error; }
QLabel#picture { background:$input; border:1px solid $line; border-radius:${radius}px; color:$muted; }
QLabel#empty { color:$muted; padding:${wide}px; }
QPushButton, QToolButton, QComboBox {
    padding:${pad}px ${gap}px; min-height:${lineHeight}px; border-radius:${radius}px;
    border:1px solid $line; background:$paper;
}
QPushButton:enabled:hover, QToolButton:enabled:hover, QComboBox:hover {
    background:$hover; border-color:$accent;
}
QPushButton:enabled:pressed, QToolButton:enabled:pressed { background:$wash; }
QPushButton:focus, QToolButton:focus, QComboBox:focus { border-color:$accent; }
QPushButton:disabled, QToolButton:disabled, QComboBox:disabled, QLineEdit:disabled {
    color:$disabled; background:$side;
}
QPushButton#primary, QToolButton#primary {
    background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #1177e1,stop:1 #045fbe);
    border-color:#015fb9; color:white; font-weight:600; padding:${pad}px ${wide}px;
}
QPushButton#primary:enabled:hover, QToolButton#primary:enabled:hover { background:$blue_hover; }
QPushButton#primary:pressed, QToolButton#primary:pressed { background:#05498b; }
QPushButton#primary:disabled, QToolButton#primary:disabled { background:$side; border-color:$line; color:$disabled; }
QPushButton#nav { text-align:left; padding:${navPad}px ${thin}px; border:1px solid transparent;
                   qproperty-iconSize: ${navIcon}px ${navIcon}px;
                   border-left:3px solid transparent; background:transparent; }
QPushButton#nav:enabled:hover { background:$hover; }
QPushButton#nav:checked { background:$wash; color:$accent; border-left-color:$blue; font-weight:600; }
QPushButton#nav:focus { border-top-color:$accent; border-bottom-color:$accent; }
QPushButton#toggle:checked, QToolButton#toggle:checked {
    background:$wash; color:$accent; border-color:$line; font-weight:600;
}
QFrame#segment QPushButton#toggle {
    color:$muted; background:transparent; padding:${slim}px ${gap}px; border-color:transparent;
    qproperty-iconSize: ${iconSize}px ${iconSize}px;
}
QFrame#segment QPushButton#toggle:enabled:hover { background:$hover; }
QFrame#segment QPushButton#toggle:checked {
    background:$paper; border-color:$rim; color:$accent; font-weight:600;
}
QFrame#segment QPushButton#toggle:focus { border-color:$accent; }
QPushButton#quiet, QToolButton#quiet {
    border-color:transparent; background:transparent; color:$accent; padding:${slim}px ${thin}px;
}
QPushButton#quiet:enabled:hover, QToolButton#quiet:enabled:hover { background:$wash; }
QPushButton#quiet:disabled, QToolButton#quiet:disabled { color:$disabled; }
QPushButton#quiet:focus, QToolButton#quiet:focus { border-color:$accent; }
QToolButton::menu-indicator { subcontrol-position:right center; subcontrol-origin:padding; }
QCheckBox { spacing:${thin}px; }
QCheckBox::indicator { width:${indicator}px; height:${indicator}px; }
QCheckBox:disabled { color:$disabled; }
QLineEdit, QPlainTextEdit, QTextEdit {
    background:$input; padding:${pad}px ${gap}px; border:1px solid $line;
    border-radius:${radius}px; min-height:${lineHeight}px;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus { border-color:$accent; background:$paper; }
QLineEdit QToolButton, QLineEdit QToolButton:enabled:hover, QLineEdit QToolButton:disabled {
    padding:0; min-height:0; border:none; background:transparent;
}
QComboBox { padding-right:${wide}px; }
QComboBox QAbstractItemView { background:$paper; border:1px solid $line; outline:0; }
QListWidget { background:transparent; border:none; outline:0; }
QTreeWidget {
    border:1px solid $line; border-radius:${radius}px; background:$paper;
    alternate-background-color:$input; outline:0;
}
QTreeWidget::item { min-height:${tree}px; padding:2px 0; }
QTreeWidget::item:enabled:hover { background:$hover; }
QTreeWidget::item:selected, QTreeWidget::item:selected:!active { background:$wash; color:$accent; }
QTreeWidget:focus { border:1px solid $accent; }
QHeaderView::section { background:$input; border:0; border-bottom:1px solid $line;
                       padding:${slim}px ${thin}px; font-weight:600; color:$muted; }
QProgressBar { min-height:6px; border:0; border-radius:3px; background:$line; text-align:center; }
QProgressBar::chunk { background:$blue; border-radius:3px; }
QMenu { background:$paper; border:1px solid $line; padding:${slim}px; }
QMenu::item { padding:${pad}px ${wide}px; border-radius:${slim}px; }
QMenu::item:selected { background:$wash; color:$accent; }
QMenu::item:disabled { color:$disabled; }
QMenu::separator { height:1px; margin:${slim}px; background:$line; }
QToolTip { background:$paper; color:$ink; border:1px solid $line; padding:${slim}px; }
QScrollBar:vertical { background:transparent; width:${scroll}px; margin:0; }
QScrollBar:horizontal { background:transparent; height:${scroll}px; margin:0; }
QScrollBar::handle { background:$line; border-radius:3px; margin:1px; }
QScrollBar::handle:vertical { min-height:32px; }
QScrollBar::handle:horizontal { min-width:32px; }
QScrollBar::handle:hover { background:$muted; }
QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
QScrollBar::add-line, QScrollBar::sub-line { height:0; width:0; border:none; background:transparent; }
QSplitter::handle { background:transparent; }
QSplitter::handle:hover { background:$wash; }
""")

INDICATORS = Template("""
QComboBox::drop-down { width:${tree}px; border:none; background:transparent; }
QComboBox::down-arrow { image:$chevron; width:${indicator}px; height:${indicator}px; }
QCheckBox::indicator { border:1px solid $muted; border-radius:${corner}px; background:$paper; }
QCheckBox::indicator:enabled:hover { background:$wash; border-color:$accent; }
QCheckBox::indicator:checked { border-color:$blue; background:$blue; image:$tick; }
QCheckBox::indicator:checked:enabled:hover { background:$blue_hover; }
QCheckBox::indicator:disabled { border-color:$line; background:$side; }
QCheckBox::indicator:disabled:checked { background:$disabled; image:$tick; }
""")


def px(widget, value):
    """Scale layout distances only. Qt handles physical monitor DPI."""
    node = widget
    while node is not None:
        scale = node.property("uiScale")
        if scale:
            return round(value * scale)
        node = node.parentWidget()
    return round(value)


def _allow_glass(app):
    if os.name != "nt" or app.platformName() != "windows":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return bool(winreg.QueryValueEx(key, "EnableTransparency")[0])
    except OSError:
        return False


def _frame(window, dark, glass):
    """Apply Windows title bar treatment when available. The client paints its own frosted surfaces."""
    if os.name != "nt" or sys.getwindowsversion().build < 22000:
        return
    import ctypes
    try:
        hwnd = ctypes.c_void_p(int(window.winId()))
        attr = ctypes.windll.dwmapi.DwmSetWindowAttribute
        # Immersive title bar, rounded corners, and Win11 22H2 system backdrop.
        for flag, number in ((20, int(dark)), (33, 2), (38, 3 if glass else 1)):
            value = ctypes.c_int(number)
            attr(hwnd, flag, ctypes.byref(value), ctypes.sizeof(value))
    except (AttributeError, OSError):
        pass


def apply_theme(app, window):
    # The offscreen Windows plugin has no installed font database by default.
    if os.name == "nt" and app.platformName() == "offscreen" and not app.property("fallbackFonts"):
        for file in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
            QFontDatabase.addApplicationFont(os.path.join(os.environ["WINDIR"], "Fonts", file))
        app.setProperty("fallbackFonts", True)
    options = preferences()
    theme = options["theme"]
    dark = theme == "dark" or (theme == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)
    colors = dict(DARK if dark else LIGHT)
    glass = options["transparency"] and _allow_glass(app)
    if not glass:
        colors.update(top=colors["paper"], bottom=colors["paper"])
    scale = options["scale"] / 100
    text = scale * options["textSize"] / 100
    density = {"compact": -2, "normal": 0, "relaxed": 2}[options["density"]]
    window.setProperty("uiScale", scale)
    window.setProperty("textScale", text)
    window.setProperty("dark", dark)
    window.setProperty("acrylic", glass)
    sizes = {"body": 15, "heading": 22, "title": 18, "section": 16, "brand": 20, "small": 14,
             "lineHeight": 21, "tree": 25}
    dims = {k: round(v * text) for k, v in sizes.items()}
    dims.update({k: round(v * scale) for k, v in {
        "panel": 16, "card": 12, "radius": 8, "pad": 6 + density, "slim": 4 + density,
        "navPad": 10 + density, "gap": 10 + density, "thin": 6 + density, "wide": 14 + density,
        "scroll": 10, "indicator": 16, "corner": 5, "iconSize": 18, "navIcon": 20}.items()})
    palette = app.style().standardPalette()
    for role, key in (
        (QPalette.ColorRole.Window, "side"), (QPalette.ColorRole.Base, "paper"),
        (QPalette.ColorRole.AlternateBase, "input"), (QPalette.ColorRole.Button, "paper"),
        (QPalette.ColorRole.WindowText, "ink"), (QPalette.ColorRole.Text, "ink"),
        (QPalette.ColorRole.ButtonText, "ink"), (QPalette.ColorRole.Highlight, "blue"),
        (QPalette.ColorRole.PlaceholderText, "muted"),
    ):
        palette.setColor(role, QColor(colors[key]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    window.setPalette(palette)
    style = STYLE.substitute(**colors, **dims)
    tick, chevron = style_image("check", "#ffffff"), style_image("down", colors["icon"])
    if tick and chevron:
        style += INDICATORS.substitute(**colors, **dims, tick=tick, chevron=chevron)
    window.setStyleSheet(style)
    recolor(window, colors["icon"], colors["accent"])
    if app.platformName() == "windows":
        _frame(window, dark, glass)
