"""Workbench preferences. Only the Save button persists edits."""
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)


DEFAULTS = {
    "theme": "system", "scale": 100, "textSize": 100, "density": "normal",
    "transparency": True, "animations": True, "source": "", "output": "",
    "fullSync": True, "syncApk": True, "verify": False, "afterSync": True,
    "expressions": True, "layers": False,
}
OPTIONS = {
    "theme": (("跟随系统", "system"), ("浅色", "light"), ("深色", "dark")),
    "scale": tuple(("自动（跟随系统）" if n == 100 else f"{n}%", n)
                   for n in (90, 100, 110, 125, 150, 175, 200)),
    "textSize": (("小 · 90%", 90), ("标准 · 100%", 100), ("大 · 110%", 110), ("特大 · 125%", 125)),
    "density": (("紧凑", "compact"), ("标准", "normal"), ("宽松", "relaxed")),
}


def preferences():
    store = QSettings("PaintingRestore", "Workbench")
    values = {}
    for key, default in DEFAULTS.items():
        try:
            value = store.value(key, default, type=type(default))
        except (ValueError, TypeError, OverflowError):
            value = default
        if key in OPTIONS and not any(item == value for _, item in OPTIONS[key]):
            value = default
        values[key] = value
    return values


def _label(text, role=""):
    label = QLabel(text, objectName=role)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class SettingsDialog(QDialog):
    """Keep a draft separate from active job, source and display state."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from .fluent import icon
        self.setWindowTitle("设置中心")
        self.setWindowIcon(icon("settings"))
        self.original = preferences()
        self.changed = set()
        self.fields = {}
        self.buttons = QButtonGroup(self)
        self.pages = QStackedWidget()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 17, 20, 17)
        layout.setSpacing(14)
        layout.addWidget(_label("设置中心", "assetHeading"))
        nav = QFrame(objectName="segment")
        nav_layout = QHBoxLayout(nav)
        nav_layout.setContentsMargins(4, 4, 4, 4)
        nav_layout.setSpacing(4)
        for index, (title, key) in enumerate((
                ("外观", "theme"), ("目录与导出", "folder"), ("同步", "sync"))):
            button = QPushButton(icon(key), title, objectName="toggle")
            button.setCheckable(True)
            button.setAutoDefault(False)
            self.buttons.addButton(button, index)
            nav_layout.addWidget(button, 1)
        self.buttons.button(0).setChecked(True)
        self.buttons.idClicked.connect(self.pages.setCurrentIndex)
        layout.addWidget(nav)
        layout.addWidget(self.pages, 1)
        self._appearance()
        self._directories()
        self._sync()
        self._populate(self.original)

        footer = QHBoxLayout()
        self.reset_button = QPushButton(icon("reset"), "恢复默认", objectName="quiet")
        self.reset_button.setAutoDefault(False)
        self.reset_button.clicked.connect(lambda: self._populate(DEFAULTS))
        footer.addWidget(self.reset_button)
        footer.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)
        save = QPushButton("保存设置", objectName="primary")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        footer.addWidget(save)
        layout.addLayout(footer)
        available = (parent.screen() if parent else self.screen()).availableGeometry()
        self.resize(min(int(640 * self.original["scale"] / 100), available.width() - 36),
                    min(int(590 * self.original["scale"] / 100), available.height() - 80))

    def _page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        panel = QWidget()
        content = QVBoxLayout(panel)
        content.setContentsMargins(0, 0, 6, 0)
        content.setSpacing(12)
        content.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll.setWidget(panel)
        self.pages.addWidget(scroll)
        return content

    @staticmethod
    def _card(page, title, hint):
        frame = QFrame(objectName="card")
        box = QVBoxLayout(frame)
        box.setContentsMargins(16, 14, 16, 14)
        box.setSpacing(10)
        box.addWidget(_label(title, "sectionHeading"))
        box.addWidget(_label(hint, "muted"))
        page.addWidget(frame)
        return box

    def _toggle(self, box, key, text):
        field = QCheckBox(text)
        self.fields[key] = field
        box.addWidget(field)

    def _appearance(self):
        page = self._page()
        box = self._card(page, "显示与排版", "界面缩放以 Windows 的显示比例为基础。只想放大文字时，请调整文字大小。")
        grid = QGridLayout()
        grid.setColumnStretch(0, 1)
        grid.setVerticalSpacing(8)
        for row, (key, text) in enumerate((
                ("theme", "主题"), ("scale", "界面缩放"),
                ("textSize", "文字大小"), ("density", "布局密度"))):
            field = QComboBox()
            field.setAccessibleName(text)
            for caption, value in OPTIONS[key]:
                field.addItem(caption, value)
            self.fields[key] = field
            label = _label(text)
            label.setBuddy(field)
            grid.addWidget(label, row, 0)
            grid.addWidget(field, row, 1)
        box.addLayout(grid)
        box = self._card(page, "视觉效果", "透明效果只影响界面。系统不支持时使用不透明背景。")
        self._toggle(box, "transparency", "使用雾白亚克力效果")
        self._toggle(box, "animations", "启用界面过渡动画")

    def _directories(self):
        page = self._page()
        box = self._card(page, "默认目录", "路径仅保存在本机。清空路径不会删除任何文件。")
        for key, title, hint in (
                ("source", "游戏资源目录", "游戏包、files 或 AssetBundles"),
                ("output", "导出目录", "留空时使用默认输出位置")):
            field = QLineEdit()
            field.setAccessibleName(title)
            field.setPlaceholderText(hint)
            field.setClearButtonEnabled(True)
            field.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            self.fields[key] = field
            row = QHBoxLayout()
            browse = QPushButton("浏览…")
            browse.setAccessibleName("选择" + title)
            browse.setAutoDefault(False)
            browse.clicked.connect(lambda checked=False, f=field, t=title: self._browse(f, t))
            row.addWidget(field, 1)
            row.addWidget(browse)
            box.addWidget(_label(title))
            box.addLayout(row)
        box = self._card(page, "静态立绘", "这些选项适用于常规导出，不改变预览中的图层和表情。")
        self._toggle(box, "expressions", "导出表情差分")
        self._toggle(box, "layers", "同时导出独立图层")

    def _browse(self, field, title):
        path = QFileDialog.getExistingDirectory(self, "选择" + title, field.text())
        if path:
            field.setText(path)

    def _sync(self):
        page = self._page()
        box = self._card(page, "MuMu 同步范围", "打开同步窗口时使用以下默认值。保存设置不会启动模拟器或下载文件。")
        self._toggle(box, "fullSync", "同步完整 AssetBundles")
        self._toggle(box, "syncApk", "同步原始 APK")
        box = self._card(page, "校验与后续操作", "逐文件校验可以检测大小相同的损坏文件，但会增加扫描时间。")
        self._toggle(box, "verify", "逐文件校验")
        self._toggle(box, "afterSync", "同步后提示增量导出当前分类")

    def _populate(self, values):
        for key, field in self.fields.items():
            if isinstance(field, QComboBox):
                field.setCurrentIndex(field.findData(values[key]))
            elif isinstance(field, QCheckBox):
                field.setChecked(values[key])
            else:
                field.setText(values[key])

    def accept(self):
        store = QSettings("PaintingRestore", "Workbench")
        self.changed = set()
        for key, field in self.fields.items():
            if isinstance(field, QComboBox):
                value = field.currentData()
            elif isinstance(field, QCheckBox):
                value = field.isChecked()
            else:
                value = field.text().strip().strip('"')
            if value != self.original[key]:
                store.setValue(key, value)
                self.changed.add(key)
        store.sync()
        if store.status() != store.Status.NoError:
            QMessageBox.warning(self, "保存失败", "无法保存设置，请检查当前用户的配置写入权限。")
            return
        super().accept()
