"""Colors and native control styling for the desktop workbench."""
from string import Template

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPalette


LIGHT = {
    "paper": "#ffffff", "side": "#f6f8fc", "input": "#f9fafc", "ink": "#182238",
    "muted": "#5e6a82", "line": "#dfe5ee", "blue": "#234fd1", "blue_hover": "#193eb4",
    "accent": "#2349be", "wash": "#eaf0ff", "hover": "#f0f4fc",
    "ok": "#177050", "error": "#ac2838",
}
DARK = {
    "paper": "#171a22", "side": "#1d222e", "input": "#202734", "ink": "#eaeefb",
    "muted": "#a9b4cb", "line": "#333d50", "blue": "#355fdc", "blue_hover": "#416be7",
    "accent": "#adbeff", "wash": "#29365c", "hover": "#252d40",
    "ok": "#7cd5b1", "error": "#ff9da5",
}

STYLE = Template("""
QWidget { color:$ink; font:10pt "Microsoft YaHei UI"; }
QWidget#workbench { background:$paper; }
QFrame#header { border-bottom:1px solid $line; }
QFrame#sourceBar { background:$side; border-bottom:1px solid $line; }
QFrame#navigation { background:$side; border-right:1px solid $line; }
QFrame#inspector { background:$side; border-left:1px solid $line; }
QScrollArea#sideScroll { background:$side; }
QFrame#commandBar, QFrame#queue { border-top:1px solid $line; }
QFrame#queue { background:$side; }
QLabel#brand { font-size:12pt; font-weight:700; }
QLabel#pageHeading { font-size:19pt; font-weight:700; }
QLabel#sectionHeading { font-size:10pt; font-weight:700; }
QLabel#assetHeading { font-size:13pt; font-weight:700; }
QLabel#muted { color:$muted; font-size:9pt; }
QLabel#ready { color:$ok; font-size:9pt; }
QLabel#error { color:$error; }
QLabel#picture { background:$input; border:1px solid $line; border-radius:8px; color:$muted; }
QLabel#empty { color:$muted; padding:14px; }
QPushButton, QToolButton {
  padding:6px 10px; min-height:19px; border-radius:6px;
  border:1px solid $line; background:$paper;
}
QPushButton:enabled:hover, QToolButton:enabled:hover { background:$hover; }
QPushButton:focus, QToolButton:focus { border-color:$accent; }
QPushButton:disabled, QToolButton:disabled { color:$muted; background:$side; }
QPushButton#primary { background:$blue; border-color:$blue; color:#fff; font-weight:700; padding:6px 16px; }
QPushButton#primary:enabled:hover { background:$blue_hover; }
QPushButton#primary:disabled { background:$side; border-color:$line; color:$muted; }
QPushButton#nav { text-align:left; padding:8px; border:1px solid transparent; background:transparent; }
QPushButton#nav:enabled:hover { background:$hover; }
QPushButton#nav:checked { background:$wash; color:$accent; border-left:2px solid $blue; font-weight:700; }
QPushButton#nav:focus { border-color:$accent; }
QPushButton#toggle:checked { background:$wash; color:$accent; border-color:$line; }
QPushButton#quiet, QToolButton#quiet { border-color:transparent; background:transparent; color:$accent; padding:4px 6px; }
QPushButton#quiet:disabled, QToolButton#quiet:disabled { color:$muted; }
QPushButton#quiet:focus, QToolButton#quiet:focus { border-color:$accent; }
QLineEdit, QPlainTextEdit { background:$input; padding:6px 8px; border:1px solid $line; border-radius:6px; }
QLineEdit:focus, QPlainTextEdit:focus { border-color:$accent; }
QListWidget { background:$paper; border:0; alternate-background-color:$paper; outline:0; }
QListWidget::item { padding:5px 7px; border-bottom:1px solid $line; }
QListWidget::item:enabled:hover, QTreeWidget::item:enabled:hover { background:$hover; }
QListWidget::item:selected, QTreeWidget::item:selected { background:$wash; color:$accent; }
QListWidget::item:selected:!active, QTreeWidget::item:selected:!active { background:$wash; color:$accent; }
QListWidget:focus, QTreeWidget:focus { border:1px solid $accent; }
QTreeWidget { border:1px solid $line; border-radius:6px; background:$paper; alternate-background-color:$input; }
QTreeWidget::item { min-height:23px; }
QHeaderView::section { background:$input; border:0; border-bottom:1px solid $line; padding:4px 6px; }
QProgressBar { min-height:5px; max-height:5px; border:0; border-radius:2px; background:$line; }
QProgressBar::chunk { background:$blue; border-radius:2px; }
QMenu { background:$paper; border:1px solid $line; padding:4px; }
QMenu::item { padding:6px 14px; }
QMenu::item:selected { background:$wash; color:$accent; }
QToolTip { background:$paper; color:$ink; border:1px solid $line; padding:4px; }
""")


def apply_theme(app, window):
    colors = DARK if app.styleHints().colorScheme() == Qt.ColorScheme.Dark else LIGHT
    palette = app.style().standardPalette()
    for role, key in (
        (QPalette.ColorRole.Window, "paper"), (QPalette.ColorRole.Base, "paper"),
        (QPalette.ColorRole.AlternateBase, "side"), (QPalette.ColorRole.Button, "paper"),
        (QPalette.ColorRole.WindowText, "ink"), (QPalette.ColorRole.Text, "ink"),
        (QPalette.ColorRole.ButtonText, "ink"), (QPalette.ColorRole.Highlight, "blue"),
        (QPalette.ColorRole.PlaceholderText, "muted"),
    ):
        palette.setColor(role, QColor(colors[key]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    window.setPalette(palette)
    window.setStyleSheet(STYLE.substitute(colors))
