"""Single-window desktop workbench for browsing local resources and exporting them."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sys
from threading import Event as StopFlag

from PySide6.QtCore import QEvent, QPoint, QPointF, QSignalBlocker, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPixmap, QPolygonF, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu,
    QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QStackedWidget, QStyle, QToolButton,
    QVBoxLayout, QWidget, QMessageBox,
)

from . import __version__, dynamic_assets
from .desktop_queue import ExportQueue
from .desktop_style import apply_theme
from .tasks import IMPORT_EXAMPLE, Job, catalog, execute, locate
from .thumbs import Thumbnails


CATEGORIES = {
    "painting": ("静态立绘", "主图 PNG、可选表情及分层", QStyle.StandardPixmap.SP_FileIcon),
    "spine": ("Spine 动态立绘", ".skel 或 .json、.atlas、PNG、parts.json", QStyle.StandardPixmap.SP_MediaPlay),
    "live2d": ("Live2D 模型", ".model3.json、.moc3、PNG、动作与清单", QStyle.StandardPixmap.SP_DriveFDIcon),
    "background": ("过场与剧情", "原尺寸 PNG", QStyle.StandardPixmap.SP_DirIcon),
    "startup": ("启动与登录", "原尺寸 PNG", QStyle.StandardPixmap.SP_DesktopIcon),
}
KEY = Qt.ItemDataRole.UserRole
LIST_ICON = QSize(40, 40)
GRID_ICON = QSize(68, 68)
GRID_CELL = QSize(163, 110)


@dataclass
class Selection:
    query: str = ""
    chosen: set[str] = field(default_factory=set)
    current: str | None = None
    chosen_only: bool = False


def label(text="", role=""):
    widget = QLabel(text, objectName=role)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(True)
    return widget


def button(text, action=None, role=""):
    widget = QPushButton(text, objectName=role)
    if action is not None:
        widget.clicked.connect(action)
    return widget


def panel(name, direction, margins, spacing):
    frame = QFrame(objectName=name)
    layout = direction(frame)
    layout.setContentsMargins(*margins)
    layout.setSpacing(spacing)
    return frame, layout


def side_panel(content, width):
    scroll = QScrollArea(objectName="sideScroll")
    scroll.setFixedWidth(width)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidgetResizable(True)
    scroll.setWidget(content)
    return scroll


def logo():
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    with QPainter(pixmap) as painter:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#234fd1"))
        painter.drawRoundedRect(0, 0, 64, 64, 15, 15)
        for y, color in ((37, "#9ab5ff"), (30, "#c6d4ff"), (23, "#ffffff")):
            painter.setBrush(QColor(color))
            painter.drawPolygon(QPolygonF([QPointF(11, y), QPointF(32, y-11),
                                            QPointF(53, y), QPointF(32, y+11)]))
    return QIcon(pixmap)


class Worker(QThread):
    update = Signal(object)

    def __init__(self, action, parent):
        super().__init__(parent)
        self.action = action
        self.stop = StopFlag()
        self.value = None
        self.error = ""

    def run(self):
        try:
            self.value = self.action(self.update.emit, self.stop.is_set)
        except Exception as error:
            self.error = str(error) or type(error).__name__


class Picture(QLabel):
    def __init__(self):
        super().__init__(objectName="picture")
        self.original = QPixmap()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setFixedHeight(172)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("游戏原图预览")

    def show_message(self, message):
        self.original = QPixmap()
        self.setText(message)

    def show_image(self, image):
        self.original = QPixmap.fromImage(image)
        self.fit()

    def fit(self):
        if not self.original.isNull():
            ratio = self.devicePixelRatioF()
            available = QSize(round(max(1, self.width() - 16) * ratio),
                              round(max(1, self.height() - 16) * ratio))
            scaled = self.original.scaled(available.boundedTo(self.original.size()),
                                          Qt.AspectRatioMode.KeepAspectRatio,
                                          Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(ratio)
            self.setPixmap(scaled)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()


class Window(QWidget):
    def __init__(self):
        super().__init__(objectName="workbench")
        self.setWindowTitle(f"碧蓝航线资源工作台 v{__version__}")
        self.setWindowIcon(logo())
        self.setAcceptDrops(True)
        self.resize(1120, 746)
        self.setMinimumSize(820, 640)

        self.root = None
        self.asset_catalogs = {}
        self.asset_kind = "painting"
        self.selections = {kind: Selection() for kind in CATEGORIES}
        self.worker = None
        self.working_job = None
        self.close_pending = False
        self.source_dirty = True
        self.export_after_scan = False
        self.items = {}
        self.list_generation = 0
        self.preview_generation = 0
        self.icon_requests = set()
        self.thumbnails = Thumbnails(self)

        shell = QVBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        shell.addWidget(self.make_header())
        shell.addWidget(self.make_source_bar())
        body = QHBoxLayout()
        body.setSpacing(0)
        body.addWidget(self.make_navigation())
        body.addWidget(self.make_browser(), 1)
        body.addWidget(self.make_inspector())
        shell.addLayout(body, 1)
        shell.addWidget(self.make_command_bar())
        self.queue = ExportQueue(self)
        self.queue.cancelRequested.connect(self.cancel_task)
        self.queue.retryRequested.connect(self.retry_job)
        self.queue.historyChanged.connect(self.refresh)
        self.queue.hide()
        shell.addWidget(self.queue)

        self.search_timer = QTimer(self, singleShot=True, interval=95)
        self.search_timer.timeout.connect(self.filter_names)
        self.icon_timer = QTimer(self, singleShot=True, interval=30)
        self.icon_timer.timeout.connect(self.load_visible_icons)
        self.list.verticalScrollBar().valueChanged.connect(self.schedule_icons)
        self.list.viewport().installEventFilter(self)
        self.find_shortcut = QShortcut(QKeySequence.StandardKey.Find, self)
        self.find_shortcut.activated.connect(self.focus_search)
        self.scan_shortcut = QShortcut(QKeySequence.StandardKey.Open, self)
        self.scan_shortcut.activated.connect(self.browse_source)
        self.app = QApplication.instance()
        apply_theme(self.app, self)
        self.app.styleHints().colorSchemeChanged.connect(self.refresh_theme)
        self.enter("painting")

    @property
    def selection(self):
        return self.selections[self.asset_kind]

    @property
    def names(self):
        return self.asset_catalogs.get(self.asset_kind, ())

    def make_header(self):
        frame, layout = panel("header", QHBoxLayout, (17, 11, 17, 11), 10)
        mark = QLabel()
        mark.setPixmap(self.windowIcon().pixmap(38, 38))
        layout.addWidget(mark)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        titles.addWidget(label("碧蓝航线资源工作台", "brand"))
        titles.addWidget(label("Painting Restore", "muted"))
        layout.addLayout(titles, 1)
        self.local_button = button("本地更新检测", self.open_local)
        layout.addWidget(self.local_button)
        self.sync_button = button("MuMu 同步与更新", self.open_sync)
        layout.addWidget(self.sync_button)
        layout.addWidget(label(f"v{__version__}  ·  Windows x64", "muted"))
        return frame

    def open_local(self):
        if not self.worker:
            from .desktop_sync import LocalDialog
            dialog = LocalDialog(self, Worker, self.source.text())
            dialog.exec()
            dialog.deleteLater()

    def open_sync(self):
        if self.worker:
            return
        from .desktop_sync import SyncDialog
        dialog = SyncDialog(self, Worker, str(self.root) if self.root else "")
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.synced:
            self.export_after_scan = dialog.after_sync.isChecked()
            self.source.setText(str(dialog.synced))
            self.scan()
        dialog.deleteLater()

    def make_source_bar(self):
        frame, layout = panel("sourceBar", QHBoxLayout, (17, 7, 17, 7), 8)
        layout.addWidget(label("资源目录"))
        self.source = QLineEdit(placeholderText="拖入游戏包体，或粘贴路径后按 Enter")
        self.source.setAccessibleName("游戏资源目录")
        self.source.setToolTip(IMPORT_EXAMPLE)
        self.source.returnPressed.connect(self.scan)
        self.source.textEdited.connect(self.source_edited)
        layout.addWidget(self.source, 1)
        self.source_browse = button("更换目录…", self.browse_source, "quiet")
        self.source_scan = button("识别", self.scan, "quiet")
        guide = button("目录指南", self.show_source_guide, "quiet")
        guide.setToolTip("查看原始 APK 的放置位置和资源目录的导入方法")
        layout.addWidget(self.source_browse)
        layout.addWidget(self.source_scan)
        layout.addWidget(guide)
        self.source_status = label("待识别", "muted")
        layout.addWidget(self.source_status)
        return frame

    def show_source_guide(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("资源目录指南")
        dialog.setMinimumWidth(510)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(8)

        layout.addWidget(label("补全立绘、背景与缩略图", "sectionHeading"))
        layout.addWidget(label("部分立绘图层、登录图和头像只存在于 APK 中。遇到缺图层或透明主图时，"
                               "请补放同渠道、同版本的原始 APK。工具会优先读取已下载的同名原图。"))
        layout.addWidget(label("APK 放在哪里", "sectionHeading"))
        layout.addWidget(label("在游戏包根目录下新建「安装包」，把原始 .apk 文件复制进去。"))
        paths = QPlainTextEdit()
        paths.setAccessibleName("游戏资源和 APK 的放置示例")
        paths.setReadOnly(True)
        paths.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        paths.setPlainText(r"D:\游戏资源\com.bilibili.azurlane" "\n"
                           r"  files\AssetBundles" "\n"
                           r"  安装包\base.apk")
        paths.setFixedHeight(paths.fontMetrics().lineSpacing() * 3 + 25)
        layout.addWidget(paths)
        layout.addWidget(label("也可把 APK 直接放在游戏包根目录，与 files 同级。保留原始 .apk 文件即可。"))

        layout.addWidget(label("选择识别目录", "sectionHeading"))
        layout.addWidget(label("点击「更换目录…」，选择示例中的游戏包根目录。也可选择同一包里的 files 或 AssetBundles。"
                               "支持拖入文件夹，或粘贴目录路径后按 Enter。"))
        layout.addWidget(label("补放 APK 后，点击顶部「识别」重新扫描，再重试缺失项目。"))
        layout.addWidget(label("找不到资源时", "sectionHeading"))
        layout.addWidget(label("如果选到了 painting、live2d 或 loadingbg 等子目录，"
                               "请返回上一级选 AssetBundles。渠道服和国际服的包名可能不同，"
                               "只要目录结构相同即可识别。某一类为空时，请确认游戏已下载该类资源。"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭")
        buttons.rejected.connect(dialog.reject)
        browse = buttons.addButton("选择文件夹…", QDialogButtonBox.ButtonRole.ActionRole)
        browse.setObjectName("primary")
        browse.setEnabled(self.worker is None)
        browse.clicked.connect(dialog.accept)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.browse_source()
        dialog.deleteLater()

    def make_navigation(self):
        frame, layout = panel("navigation", QVBoxLayout, (9, 17, 9, 11), 5)
        layout.addWidget(label("资源类型", "sectionHeading"))
        layout.addSpacing(5)
        group = QButtonGroup(self)
        self.categories = {}
        for kind, (title, _, symbol) in CATEGORIES.items():
            entry = button(title, lambda checked=False, k=kind: self.enter(k), "nav")
            entry.setCheckable(True)
            entry.setIcon(self.style().standardIcon(symbol))
            group.addButton(entry)
            layout.addWidget(entry)
            self.categories[kind] = entry
        layout.addStretch(1)
        layout.addWidget(label("个人非商业使用", "muted"))
        return side_panel(frame, 160)

    def make_browser(self):
        frame, layout = panel("browser", QVBoxLayout, (15, 14, 15, 7), 8)
        heading = QHBoxLayout()
        title = QVBoxLayout()
        title.setSpacing(2)
        self.title = label(role="pageHeading")
        self.library_count = label(role="muted")
        title.addWidget(self.title)
        title.addWidget(self.library_count)
        heading.addLayout(title, 1)
        group = QButtonGroup(self)
        for index, text in enumerate(("列表", "图格")):
            view = button(text, role="toggle")
            view.setCheckable(True)
            group.addButton(view, index)
            heading.addWidget(view)
        group.button(0).setChecked(True)
        group.idClicked.connect(self.change_view)
        layout.addLayout(heading)
        self.search = QLineEdit(placeholderText="搜索资源名，例如 jishang_3")
        self.search.setAccessibleName("搜索资源")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_changed)
        layout.addWidget(self.search)
        filters = QHBoxLayout()
        self.match_count = label(role="muted")
        filters.addWidget(self.match_count, 1)
        self.chosen_only = QCheckBox("仅已选")
        self.chosen_only.toggled.connect(self.set_chosen_only)
        filters.addWidget(self.chosen_only)
        self.select_visible = button("全选结果", self.toggle_visible, "quiet")
        filters.addWidget(self.select_visible)
        self.select_menu = QToolButton(objectName="quiet")
        self.select_menu.setText("选择…")
        menu = QMenu(self.select_menu)
        menu.addAction("勾选本类全部", self.select_all)
        menu.addAction("清空本类勾选", self.clear_selection)
        self.select_menu.setMenu(menu)
        self.select_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        filters.addWidget(self.select_menu)
        layout.addLayout(filters)

        self.browser_stack = QStackedWidget()
        self.list = QListWidget()
        self.list.setAccessibleName("资源列表")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setUniformItemSizes(True)
        self.list.setIconSize(LIST_ICON)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.itemChanged.connect(self.item_checked)
        self.list.currentItemChanged.connect(self.current_changed)
        self.browser_stack.addWidget(self.list)
        self.empty = label(role="empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.browser_stack.addWidget(self.empty)
        layout.addWidget(self.browser_stack, 1)
        return frame

    def make_inspector(self):
        frame, layout = panel("inspector", QVBoxLayout, (14, 16, 14, 11), 8)
        layout.addWidget(label("资源详情", "sectionHeading"))
        self.picture = Picture()
        layout.addWidget(self.picture)
        image_controls = QHBoxLayout()
        self.image_source = label(role="muted")
        image_controls.addWidget(self.image_source, 1)
        self.image_mode = QButtonGroup(self)
        for index, text in enumerate(("船坞图", "头像")):
            choice = button(text, role="toggle")
            choice.setCheckable(True)
            self.image_mode.addButton(choice, index)
            image_controls.addWidget(choice)
        self.image_mode.button(0).setChecked(True)
        self.image_mode.idClicked.connect(lambda _: self.request_preview())
        layout.addLayout(image_controls)
        self.thumbnail_guide = button("缩略图与 APK 放置说明", self.show_source_guide, "quiet")
        self.thumbnail_guide.hide()
        layout.addWidget(self.thumbnail_guide, 0, Qt.AlignmentFlag.AlignLeft)
        self.asset_title = label(role="assetHeading")
        self.asset_title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.asset_title)
        self.variant = label(role="muted")
        layout.addWidget(self.variant)
        layout.addSpacing(4)
        layout.addWidget(label("导出文件", "sectionHeading"))
        self.files = label(role="muted")
        layout.addWidget(self.files)
        self.expressions = QCheckBox("导出表情差分")
        self.expressions.setChecked(True)
        layout.addWidget(self.expressions)
        self.layers = QCheckBox("同时输出分层 PNG")
        layout.addWidget(self.layers)
        self.related = button("", self.open_related, "quiet")
        layout.addWidget(self.related, 0, Qt.AlignmentFlag.AlignLeft)
        layout.addStretch(1)
        return side_panel(frame, 276)

    def make_command_bar(self):
        frame, row = panel("commandBar", QHBoxLayout, (16, 9, 16, 11), 8)
        row.setAlignment(Qt.AlignmentFlag.AlignBottom)
        location = QVBoxLayout()
        location.setSpacing(3)
        location.addWidget(label("输出目录", "muted"))
        self.out = QLineEdit(placeholderText="选择或粘贴输出目录")
        self.out.setAccessibleName("输出目录")
        self.out.textChanged.connect(self.refresh)
        location.addWidget(self.out)
        row.addLayout(location, 1)
        row.addWidget(button("浏览…", self.browse_output))
        self.check_menu = QToolButton()
        self.check_menu.setText("素材检查")
        menu = QMenu(self.check_menu)
        self.check_selected = menu.addAction("检查所选", lambda: self.start_check(False))
        menu.addAction("检查全部静态立绘", lambda: self.start_check(True))
        self.check_menu.setMenu(menu)
        self.check_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.check_menu)
        self.incremental = QToolButton()
        self.incremental.setText("增量导出")
        choices = QMenu(self.incremental)
        for mode, title in (("changed", "新增、变化及缺失"), ("new", "仅从未导出"),
                            ("missing", "补齐缺失或失败")):
            choices.addAction(title, lambda checked=False, m=mode: self.start_incremental(m))
        self.incremental.setMenu(choices)
        self.incremental.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        row.addWidget(self.incremental)
        self.queue_button = button("导出队列", self.toggle_queue)
        row.addWidget(self.queue_button)
        self.export_button = button("导出所选", self.start_export, "primary")
        row.addWidget(self.export_button)
        return frame

    def refresh_theme(self, *_):
        apply_theme(self.app, self)

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def enter(self, kind):
        self.asset_kind = kind
        self.categories[kind].setChecked(True)
        self.title.setText(CATEGORIES[kind][0])
        self.files.setText(CATEGORIES[kind][1])
        for widget in (self.expressions, self.layers, self.check_menu):
            widget.setVisible(kind == "painting")
        with QSignalBlocker(self.search), QSignalBlocker(self.chosen_only):
            self.search.setText(self.selection.query)
            self.chosen_only.setChecked(self.selection.chosen_only)
        self.search_timer.stop()
        self.filter_names()

    def search_changed(self, text):
        self.selection.query = text
        self.search_timer.start()

    def set_chosen_only(self, checked):
        self.selection.chosen_only = checked
        self.filter_names()

    def change_view(self, view):
        grid = view == 1
        self.list.setViewMode(QListView.ViewMode.IconMode if grid else QListView.ViewMode.ListMode)
        self.list.setIconSize(GRID_ICON if grid else LIST_ICON)
        self.list.setGridSize(GRID_CELL if grid else QSize())
        self.list.setWordWrap(grid)
        self.filter_names()

    def filter_names(self):
        key = self.selection.query.strip().casefold()
        visible = [name for name in self.names if key in name.casefold() and
                   (not self.selection.chosen_only or name in self.selection.chosen)]
        self.list_generation += 1
        self.icon_requests.clear()
        self.items.clear()
        with QSignalBlocker(self.list):
            self.list.setUpdatesEnabled(False)
            try:
                self.list.clear()
                for name in visible:
                    caption = name + ("  ·  ASMR" if name.casefold().endswith("_asmr") else "")
                    item = QListWidgetItem(caption)
                    item.setData(KEY, name)
                    item.setToolTip(name)
                    if self.list.viewMode() == QListView.ViewMode.IconMode:
                        item.setSizeHint(GRID_CELL)
                    elif self.asset_kind not in dynamic_assets.IMAGE_DIRS:
                        item.setSizeHint(QSize(0, 51))
                    if self.asset_kind not in dynamic_assets.IMAGE_DIRS or self.list.viewMode() == QListView.ViewMode.IconMode:
                        item.setIcon(self.thumbnails.blank)
                    item.setCheckState(Qt.CheckState.Checked if name in self.selection.chosen else Qt.CheckState.Unchecked)
                    self.list.addItem(item)
                    self.items[name] = item
                focus = self.items.get(self.selection.current)
                if focus is None and visible:
                    focus = self.items[visible[0]]
                self.list.setCurrentItem(focus)
            finally:
                self.list.setUpdatesEnabled(True)
        self.browser_stack.setCurrentIndex(0 if visible else 1)
        if not visible:
            if not self.root:
                text = "请先选择游戏资源目录\n支持游戏包根目录、files 或 AssetBundles"
            elif not self.names:
                text = "此包体没有这一类可导出的资源。"
            elif self.selection.chosen_only:
                text = "当前筛选中没有已选资源。"
            else:
                text = "没有匹配的资源，请试试更短的名称。"
            self.empty.setText(text)
        self.current_changed(focus)
        self.schedule_icons()
        self.refresh()

    def item_checked(self, item):
        name = item.data(KEY)
        checked = item.checkState() == Qt.CheckState.Checked
        if checked == (name in self.selection.chosen):
            return
        if checked:
            self.selection.chosen.add(name)
        else:
            self.selection.chosen.discard(name)
        if self.selection.chosen_only:
            QTimer.singleShot(0, self.filter_names)
        self.refresh()

    def toggle_visible(self):
        if self.search_timer.isActive():
            self.search_timer.stop()
            self.filter_names()
        chosen = self.selection.chosen
        if chosen.issuperset(self.items):
            chosen.difference_update(self.items)
        else:
            chosen.update(self.items)
        self.filter_names()

    def select_all(self):
        self.selection.chosen.update(self.names)
        self.filter_names()

    def clear_selection(self):
        self.selection.chosen.clear()
        self.filter_names()

    def current_changed(self, item, _previous=None):
        name = item.data(KEY) if item is not None else None
        if name:
            self.selection.current = name
        self.asset_title.setText(name or "请选择资源")
        asmr = bool(name and name.casefold().endswith("_asmr"))
        self.variant.setText("ASMR 模式" if asmr else CATEGORIES[self.asset_kind][0] if name else "")
        alternate = name[:-5] if asmr else f"{name}_asmr" if name else ""
        self.related_name = alternate if alternate in self.names and alternate != name else None
        self.related.setVisible(bool(self.related_name))
        self.related.setText("查看常规版本 →" if asmr else "查看 ASMR 版本 →")
        self.request_preview(name)

    def open_related(self):
        if not self.related_name:
            return
        name = self.related_name
        if name not in self.items:
            self.selection.current = name
            self.selection.query = ""
            self.selection.chosen_only = False
            self.enter(self.asset_kind)
        if name in self.items:
            self.list.setCurrentItem(self.items[name])
            self.list.scrollToItem(self.items[name])

    def request_preview(self, name=None):
        self.preview_generation += 1
        generation = self.preview_generation
        if name is None and self.list.currentItem() is not None:
            name = self.list.currentItem().data(KEY)
        is_scene = self.asset_kind in dynamic_assets.IMAGE_DIRS
        for choice in self.image_mode.buttons():
            choice.setVisible(bool(name) and not is_scene)
        self.image_source.clear()
        self.image_source.setToolTip("")
        self.thumbnail_guide.hide()
        if not self.root or not name:
            self.picture.show_message("选择资源后查看原图")
            return
        self.picture.show_message("正在读取包体中的原图…")
        mode = "icon" if self.image_mode.checkedId() == 1 and not is_scene else "portrait"

        def show(image, source):
            if generation != self.preview_generation or self.close_pending:
                return
            if image.isNull():
                self.picture.show_message("包体没有提供可用的预览图" if is_scene else
                                          "未找到原图\n部分缩略图需要原始 APK")
                self.thumbnail_guide.setVisible(not is_scene)
                return
            bundle, _, original = source.partition("/")
            if is_scene:
                description = "包体原图"
            else:
                description = "船坞图" if bundle == "shipyardicon" else "方形头像"
                if original and original.casefold() != name.casefold():
                    description = "共用" + description
            self.image_source.setText(description if is_scene else
                                      f"{description} · {image.width()}×{image.height()}")
            self.image_source.setToolTip(source)
            self.picture.show_image(image)

        self.thumbnails.request(self.root, name, mode, show)

    def eventFilter(self, obj, event):
        if obj is self.list.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.schedule_icons()
        return super().eventFilter(obj, event)

    def schedule_icons(self, *_):
        if hasattr(self, "icon_timer"):
            self.icon_timer.start()

    def load_visible_icons(self):
        if not self.root or not self.list.isVisible() or self.close_pending:
            return
        if self.asset_kind in dynamic_assets.IMAGE_DIRS and self.list.viewMode() == QListView.ViewMode.ListMode:
            return
        viewport = self.list.viewport()
        grid = self.list.viewMode() == QListView.ViewMode.IconMode
        xs = range(9, viewport.width(), 54) if grid else (9, max(9, viewport.width() // 2))
        ys = range(2, viewport.height(), 35 if grid else 20)
        rows = {self.list.indexAt(QPoint(x, y)).row() for x in xs for y in ys}
        generation = self.list_generation
        for row in sorted(rows):
            if row < 0:
                continue
            name = self.list.item(row).data(KEY)
            if name in self.icon_requests:
                continue
            self.icon_requests.add(name)

            def show(image, _source, name=name):
                if generation == self.list_generation and not self.close_pending:
                    if image.isNull():
                        self.icon_requests.discard(name)
                    else:
                        self.items[name].setIcon(QIcon(QPixmap.fromImage(image)))

            self.thumbnails.request(self.root, name, "icon", show)

    def source_edited(self, _text):
        self.source_dirty = True
        self.set_source_status("待识别", "muted")
        self.refresh()

    def set_source_status(self, text, role, detail=""):
        self.source_status.setText(text)
        self.source_status.setToolTip(detail)
        self.source_status.setObjectName(role)
        self.source_status.style().unpolish(self.source_status)
        self.source_status.style().polish(self.source_status)
        self.source.setToolTip(detail or IMPORT_EXAMPLE)

    def browse_source(self):
        if self.worker:
            return
        chosen = QFileDialog.getExistingDirectory(self, "选择游戏资源目录", self.source.text().strip())
        if chosen:
            self.source.setText(chosen)
            self.scan()

    def browse_output(self):
        chosen = QFileDialog.getExistingDirectory(self, "选择输出目录", self.out.text().strip())
        if chosen:
            self.out.setText(chosen)

    def run_worker(self, action, finished, event_handler=None):
        worker = Worker(action, self)
        self.worker = worker
        if event_handler is not None:
            worker.update.connect(event_handler)
        worker.finished.connect(finished)
        worker.start()
        self.refresh()

    def release_worker(self):
        worker = self.worker
        self.worker = None
        worker.deleteLater()
        return worker

    def scan(self):
        if self.worker:
            return
        text = self.source.text().strip().strip('"')
        if not text:
            self.set_source_status("请选择目录", "error", IMPORT_EXAMPLE)
            self.source.setFocus()
            return
        self.source_dirty = True
        self.set_source_status("正在识别…", "muted")

        def action(_, stopped):
            root = locate(text)
            catalogs = {}
            for kind in CATEGORIES:
                if stopped():
                    return None
                catalogs[kind] = catalog(root, kind)
            return root, catalogs

        self.run_worker(action, self.scan_done)

    def scan_done(self):
        worker = self.release_worker()
        export_after_scan, self.export_after_scan = self.export_after_scan, False
        if self.close_pending:
            self.close()
            return
        if worker.error or worker.value is None:
            detail = worker.error or IMPORT_EXAMPLE
            self.set_source_status("识别失败", "error", detail)
            if self.root is None:
                self.empty.setText(detail)
            self.refresh()
            return
        root, catalogs = worker.value
        old_default = str(self.root.parent / "还原输出") if self.root else ""
        self.thumbnails.reset()
        if self.root != root:
            self.selections = {kind: Selection() for kind in CATEGORIES}
        else:
            for kind, names in catalogs.items():
                self.selections[kind].chosen.intersection_update(names)
        self.root = root
        self.asset_catalogs = catalogs
        self.source_dirty = False
        self.source.setText(str(root))
        self.set_source_status("已识别", "ready")
        if not self.out.text().strip() or self.out.text().strip() == old_default:
            self.out.setText(str(root.parent / "还原输出"))
        kind = self.asset_kind if catalogs[self.asset_kind] else next(
            (key for key in CATEGORIES if catalogs[key]), self.asset_kind)
        self.enter(kind)
        if export_after_scan and self.names:
            self.start_incremental("changed")

    def refresh(self, *_):
        active = self.worker is not None
        ready = self.root is not None and not self.source_dirty
        choices = len(self.selection.chosen)
        has_output = bool(self.out.text().strip().strip('"'))
        self.source.setEnabled(not active)
        self.source_scan.setEnabled(not active and bool(self.source.text().strip()))
        self.source_browse.setEnabled(not active)
        self.sync_button.setEnabled(not active)
        self.local_button.setEnabled(not active)
        self.incremental.setEnabled(ready and not active and bool(self.names) and has_output)
        self.search.setEnabled(bool(self.names))
        self.select_menu.setEnabled(bool(self.names))
        self.select_visible.setEnabled(bool(self.items))
        checked = bool(self.items) and self.selection.chosen.issuperset(self.items)
        self.select_visible.setText("取消全选" if checked else "全选结果")
        self.chosen_only.setEnabled(bool(self.names))
        self.library_count.setText(f"当前包体 · {len(self.names)} 项资源" if self.root else "等待识别游戏资源")
        self.match_count.setText(f"{len(self.items)} 项匹配 · 已选 {choices} 项")
        self.export_button.setText(f"导出所选 {choices} 项" if choices else "导出所选")
        self.export_button.setEnabled(ready and not active and bool(choices) and has_output)
        self.check_selected.setEnabled(bool(choices))
        self.check_menu.setEnabled(ready and not active and bool(self.names) and has_output)
        count = self.queue.count
        self.queue_button.setText(f"导出队列  {count}" if count else "导出队列")
        self.queue_button.setToolTip("展开或收起任务结果")

    def start_export(self):
        self.create_job(False, False)

    def start_incremental(self, mode):
        if self.worker or not self.root or self.source_dirty:
            return
        count = len(self.selection.chosen) or len(self.names)
        scope = "所选" if self.selection.chosen else "当前分类全部"
        message = (f"检查{scope} {count} 项{CATEGORIES[self.asset_kind][0]}。\n"
                   "第一次使用时，没有导出记录的条目会重新导出。"
                   "静态图片将更新同名成品，动态模型会保留已有目录。\n"
                   f"输出至 {self.out.text()}\n是否继续？")
        if QMessageBox.question(self, "增量导出", message) == QMessageBox.StandardButton.Yes:
            self.create_job(False, not self.selection.chosen, mode)

    def start_check(self, all_names):
        self.create_job(True, all_names)

    def create_job(self, check, all_names, mode="all"):
        if self.worker or not self.root or self.source_dirty:
            return
        names = tuple(self.names if all_names else sorted(self.selection.chosen))
        output = self.out.text().strip().strip('"')
        if not output or not names:
            return
        job = Job(self.root, Path(output).expanduser(), names, check=check,
                  expressions=self.expressions.isChecked(), layers=self.layers.isChecked(),
                  asset_kind=self.asset_kind, mode=mode)
        self.start(job)

    def start(self, job):
        if self.worker:
            return
        self.working_job = job
        title = "素材检查" if job.check else CATEGORIES[job.asset_kind][0]
        self.queue.show()
        self.queue.begin(job, title)
        self.run_worker(lambda notify, stopped: execute(job, notify, stopped), self.finished, self.queue.update)

    def retry_job(self, job):
        self.start(job)

    def finished(self):
        worker = self.release_worker()
        self.working_job = None
        self.queue.finish(worker.value or [], worker.error)
        self.refresh()
        if self.close_pending:
            self.close()

    def toggle_queue(self):
        self.queue.setVisible(not self.queue.isVisible())

    def cancel_task(self):
        if self.worker and self.working_job:
            self.worker.stop.set()
            self.queue.request_cancel()

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if not self.worker and len(urls) == 1 and urls[0].isLocalFile() and Path(urls[0].toLocalFile()).is_dir():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if not self.worker and len(urls) == 1 and urls[0].isLocalFile() and Path(urls[0].toLocalFile()).is_dir():
            self.source.setText(urls[0].toLocalFile())
            self.scan()
            event.acceptProposedAction()

    def closeEvent(self, event):
        if self.worker:
            self.close_pending = True
            self.worker.stop.set()
            if self.working_job:
                self.queue.request_cancel()
            event.ignore()
        else:
            self.close_pending = True
            self.preview_generation += 1
            self.list_generation += 1
            self.search_timer.stop()
            self.icon_timer.stop()
            self.thumbnails.close()
            event.accept()


def gui():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window()
    window.show()
    return app.exec()
