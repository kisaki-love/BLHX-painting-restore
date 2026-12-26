"""Single-window desktop workbench for browsing local resources and exporting them."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
import sys
from threading import Event as StopFlag

from PySide6.QtCore import QEvent, QPoint, QSignalBlocker, QSize, Qt, QThread, QTimer, Signal, QPropertyAnimation
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
    QFrame, QHBoxLayout, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem, QMenu,
    QPlainTextEdit, QPushButton, QScrollArea, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget, QMessageBox, QSplitter, QGraphicsOpacityEffect,
)

from . import __version__
from .desktop_queue import ExportQueue
from .desktop_style import apply_theme, px
from .fluent import icon
from .settings import preferences, SettingsDialog
from .canvas import Canvas
from .cards import CardDelegate
from .incremental import Receipts
from .tasks import IMPORT_EXAMPLE, Job, catalog, execute, locate
from .thumbs import Thumbnails


CATEGORIES = {
    "painting": ("静态立绘", "主图 PNG、可选表情及分层"),
    "spine": ("Spine 动态立绘", ".skel 或 .json、.atlas、PNG、parts.json"),
    "live2d": ("Live2D 模型", ".model3.json、.moc3、PNG、动作与清单"),
    "background": ("过场与剧情", "原尺寸 PNG"),
    "startup": ("启动与登录", "原尺寸 PNG"),
}
KEY = Qt.ItemDataRole.UserRole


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


def action_button(title, symbol, callback, role="quiet"):
    control = button(title, callback, role)
    control.setIcon(icon(symbol))
    control.setAccessibleName(title)
    control.setToolTip(title)
    return control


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


class Window(QWidget):
    def __init__(self):
        super().__init__(objectName="workbench")
        self.setWindowTitle(f"碧蓝航线资源工作台 v{__version__}")
        self.setWindowIcon(icon("logo"))
        self.setAcceptDrops(True)
        self.app = QApplication.instance()
        self.options = preferences()
        self.gallery = True
        self.thumb_mode = "portrait"
        self.active_preview = None
        self.records = {}
        self.resize(min(1520, self.screen().availableGeometry().width() - 40),
                    min(960, self.screen().availableGeometry().height() - 65))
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
        self.icon_requests = set()
        self.thumbnails = Thumbnails(self)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroller = QScrollArea()
        self.scroller.setWidgetResizable(True)
        self.scroller.setFrameShape(QFrame.Shape.NoFrame)
        outer.addWidget(self.scroller)
        self.page = QWidget()
        self.scroller.setWidget(self.page)
        shell = QVBoxLayout(self.page)
        shell.setContentsMargins(12, 8, 12, 10)
        shell.setSpacing(9)
        shell.addWidget(self.make_header())
        self.source_bar = self.make_source_bar()
        shell.addWidget(self.source_bar)
        body = QHBoxLayout()
        body.setSpacing(10)
        self.side = self.make_navigation()
        body.addWidget(self.side)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(10)
        self.browser = self.make_browser()
        self.fade = QGraphicsOpacityEffect(self.browser)
        self.fade.setOpacity(1)
        self.browser.setGraphicsEffect(self.fade)
        self.transition = QPropertyAnimation(self.fade, b"opacity", self)
        self.transition.setDuration(145)
        self.transition.setStartValue(.68)
        self.transition.setEndValue(1.0)
        self.split.addWidget(self.browser)
        self.canvas = Canvas()
        self.split.addWidget(self.canvas)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.workspace = QStackedWidget()
        self.workspace.addWidget(self.make_welcome())
        self.workspace.addWidget(self.split)
        body.addWidget(self.workspace, 1)
        shell.addLayout(body, 1)
        self.dock = self.make_command_bar()
        shell.addWidget(self.dock)
        self.dock.hide()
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
        self.resize_timer = QTimer(self, singleShot=True, interval=50)
        self.resize_timer.timeout.connect(self.fit_grid)
        self.manual_split = False
        self.split.splitterMoved.connect(self.manual_width)
        self.receipt_timer = QTimer(self, singleShot=True, interval=250)
        self.receipt_timer.timeout.connect(self.update_records)
        self.out.textChanged.connect(lambda *_: self.receipt_timer.start())
        self.app.styleHints().colorSchemeChanged.connect(self.refresh_theme)
        self.refresh_theme()
        self.enter("painting")
        self.change_view(1)
        if self.options["output"]:
            self.out.setText(self.options["output"])
        if self.options["source"]:
            self.source.setText(self.options["source"])
            QTimer.singleShot(0, self.scan)

    @property
    def selection(self):
        return self.selections[self.asset_kind]

    @property
    def names(self):
        return self.asset_catalogs.get(self.asset_kind, ())

    def make_welcome(self):
        frame, layout = panel("panel", QVBoxLayout, (18, 22, 18, 22), 15)
        layout.addStretch()
        self.emblem = QLabel()
        layout.addWidget(self.emblem, 0, Qt.AlignmentFlag.AlignCenter)
        title = label("打开你的资源库", "pageHeading")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)
        self.intro = label("将游戏包、files 或 AssetBundles 文件夹拖到这里，或从 MuMu 同步。", "muted")
        self.intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.intro)
        actions = QHBoxLayout()
        actions.addStretch()
        self.pick_folder = action_button("选择本地目录", "folder", self.browse_source, "primary")
        self.pick_mumu = action_button("从 MuMu 同步", "sync", self.open_sync, "")
        actions.addWidget(self.pick_folder)
        actions.addWidget(self.pick_mumu)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addWidget(button("查看资源目录与 APK 放置说明", self.show_source_guide, "quiet"),
                         0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch()
        return frame

    def make_header(self):
        frame, layout = panel("header", QHBoxLayout, (8, 3, 8, 3), 10)
        self.brand = QLabel()
        layout.addWidget(self.brand)
        self.app_title = label("碧蓝航线资源工作台", "brand")
        self.app_title.setWordWrap(False)
        layout.addWidget(self.app_title)
        layout.addStretch()
        self.views = QButtonGroup(self)
        switch, modes = panel("segment", QHBoxLayout, (3, 3, 3, 3), 3)
        for i, title, glyph in ((1, "画廊", "gallery"), (0, "工作台", "work")):
            btn = action_button(title, glyph, None, "toggle")
            btn.setCheckable(True)
            self.views.addButton(btn, i)
            modes.addWidget(btn)
        self.views.button(1).setChecked(True)
        self.views.idClicked.connect(self.change_view)
        layout.addWidget(switch)
        layout.addStretch()
        self.local_button = action_button("本地更新", "update", self.open_local)
        self.sync_button = action_button("MuMu 同步", "sync", self.open_sync)
        self.settings_button = action_button("设置", "settings", self.open_settings)
        self.settings_button.setText("")
        for control in (self.local_button, self.sync_button, self.settings_button):
            layout.addWidget(control)
        return frame

    def open_settings(self):
        if self.worker:
            return
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.options = preferences()
            self.refresh_theme()
            for key, control in (("layers", self.layers), ("expressions", self.expressions)):
                if key in dialog.changed:
                    control.setChecked(self.options[key])
            if "output" in dialog.changed:
                self.out.setText(self.options["output"] or
                                 (str(self.root.parent / "还原输出") if self.root else ""))
            if "source" in dialog.changed and self.options["source"]:
                self.source.setText(self.options["source"])
                self.scan()
        dialog.deleteLater()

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
        self.source_browse = action_button("更换目录", "folder", self.browse_source)
        self.source_scan = button("识别", self.scan, "quiet")
        guide = button("目录指南", self.show_source_guide, "quiet")
        self.guide = guide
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
        dialog.resize(min(640, self.width()-40), min(640, self.height()-40))
        container = QVBoxLayout(dialog)
        container.setContentsMargins(16, 16, 16, 16)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content, layout = panel("panel", QVBoxLayout, (18, 16, 18, 14), 12)
        scroll.setWidget(content)
        container.addWidget(scroll)
        layout.addWidget(label("导入游戏资源", "pageHeading"))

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
        container.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.browse_source()
        dialog.deleteLater()

    def make_navigation(self):
        frame, layout = panel("navigation", QVBoxLayout, (5, 12, 5, 8), 6)
        self.nav_head = label("资源库", "sectionHeading")
        layout.addWidget(self.nav_head)
        self.category_group = QButtonGroup(self)
        self.categories = {}
        for kind, (title, _) in CATEGORIES.items():
            entry = action_button(title, kind, lambda checked=False, k=kind: self.enter(k), "nav")
            entry.setCheckable(True)
            self.category_group.addButton(entry)
            layout.addWidget(entry)
            self.categories[kind] = entry
        layout.addSpacing(12)
        self.space_head = label("我的工作区", "sectionHeading")
        layout.addWidget(self.space_head)
        self.queue_button = action_button("导出队列", "queue", self.toggle_queue, "nav")
        self.source_toggle = action_button("资源目录", "folder", self.toggle_source, "nav")
        self.help_button = action_button("目录指南", "help", self.show_source_guide, "nav")
        for item in (self.queue_button, self.source_toggle, self.help_button):
            layout.addWidget(item)
        layout.addStretch(1)
        self.summary = label("等待导入资源", "muted")
        layout.addWidget(self.summary)
        self.license_text = label(f"v{__version__} · 个人非商业", "muted")
        layout.addWidget(self.license_text)
        return side_panel(frame, 184)

    def toggle_source(self):
        self.source_bar.setVisible(self.source_bar.isHidden())
        if not self.source_bar.isHidden():
            self.source.setFocus()

    def make_browser(self):
        frame, layout = panel("library", QVBoxLayout, (14, 14, 14, 10), 8)
        heading = QHBoxLayout()
        self.title = label(role="pageHeading")
        self.library_count = label(role="muted")
        heading.addWidget(self.title)
        heading.addWidget(self.library_count, 1)
        self.select_menu = QToolButton(objectName="quiet")
        self.select_menu.setText("更多")
        self.select_menu.setAccessibleName("选择与缩略图选项")
        menu = QMenu(self.select_menu)
        menu.addAction("勾选本类全部", self.select_all)
        menu.addAction("清空本类勾选", self.clear_selection)
        menu.addSeparator()
        menu.addAction("使用船坞图", lambda: self.set_thumb_mode("portrait"))
        menu.addAction("使用方形头像", lambda: self.set_thumb_mode("icon"))
        self.select_menu.setMenu(menu)
        self.select_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        heading.addWidget(self.select_menu)
        layout.addLayout(heading)
        self.search = QLineEdit(placeholderText="搜索资源名，例如 jishang_3")
        self.search.setAccessibleName("搜索资源")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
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
        layout.addLayout(filters)
        self.related = button("", self.open_related, "quiet")
        layout.addWidget(self.related)

        self.browser_stack = QStackedWidget()
        self.list = QListWidget()
        self.list.setAccessibleName("资源列表")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setUniformItemSizes(True)
        self.delegate = CardDelegate(self.list)
        self.list.setItemDelegate(self.delegate)
        self.list.setMouseTracking(True)
        self.list.setSpacing(0)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setMovement(QListView.Movement.Static)
        self.list.itemChanged.connect(self.item_checked)
        self.list.currentItemChanged.connect(self.current_changed)
        self.browser_stack.addWidget(self.list)
        self.empty = label(role="empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        welcome, box = panel("card", QVBoxLayout, (12, 14, 12, 14), 12)
        box.addStretch()
        self.empty_mark = QLabel()
        self.empty_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        box.addWidget(self.empty_mark)
        box.addWidget(self.empty)
        self.welcome_browse = action_button("选择游戏目录", "folder", self.browse_source, "primary")
        box.addWidget(self.welcome_browse, 0, Qt.AlignmentFlag.AlignCenter)
        box.addStretch()
        self.browser_stack.addWidget(welcome)
        layout.addWidget(self.browser_stack, 1)
        self.files = label(role="muted")
        layout.addWidget(self.files)
        return frame

    def make_command_bar(self):
        frame, row = panel("dock", QHBoxLayout, (12, 9, 12, 9), 9)
        self.out = QLineEdit(placeholderText="选择输出目录")
        self.out.setAccessibleName("输出目录")
        self.out.textChanged.connect(self.refresh)
        self.out.addAction(icon("folder"), QLineEdit.ActionPosition.LeadingPosition)
        row.addWidget(self.out, 1)
        self.output_browse = action_button("浏览", "folder", self.browse_output)
        row.addWidget(self.output_browse)
        self.expressions = QCheckBox("表情差分")
        self.layers = QCheckBox("导出分层")
        self.expressions.setChecked(self.options["expressions"])
        self.layers.setChecked(self.options["layers"])
        row.addWidget(self.expressions)
        row.addWidget(self.layers)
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

        self.export_button = action_button("导出所选", "export", self.start_export, "primary")
        row.addWidget(self.export_button)
        return frame

    def refresh_theme(self, *_):
        apply_theme(self.app, self)
        self.emblem.setPixmap(icon("logo").pixmap(QSize(px(self, 76), px(self, 76)), self.devicePixelRatioF()))
        self.canvas.refresh_style()
        self.brand.setPixmap(icon("logo").pixmap(QSize(px(self, 39), px(self, 39)), self.devicePixelRatioF()))
        self.empty_mark.setPixmap(icon("gallery").pixmap(QSize(px(self, 42), px(self, 42)), self.devicePixelRatioF()))
        for control in (*self.categories.values(), self.source_toggle, self.help_button,
                        self.queue_button, self.local_button, self.sync_button,
                        self.settings_button, *self.views.buttons()):
            control.setIconSize(QSize(px(self, 20), px(self, 20)))
        self.adapt()
        self.balance()
        self.resize_timer.start()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "resize_timer"):
            self.adapt()
            if not self.manual_split:
                self.balance()
            self.resize_timer.start()

    def manual_width(self, *_):
        self.manual_split = True

    def balance(self):
        width = max(self.width(), self.page.minimumWidth()) - self.side.width() - 45
        left = min(px(self, 510 if self.gallery else 380), int(width * (.42 if self.gallery else .33)))
        self.split.setSizes([left, width - left])

    def adapt(self):
        width = self.width()
        # Preserve the requested text scale even when the desktop has fewer
        # logical pixels than the combined minimum widths of both panes.
        scale = max(self.property("textScale"), self.property("uiScale"))
        self.page.setMinimumSize(round(755 * scale), round(568 * scale))
        compact = width < px(self, 1150)
        narrow = width < px(self, 950)
        self.app_title.setVisible(not narrow)
        for item in (self.local_button, self.sync_button, self.output_browse):
            item.setText("" if compact else item.accessibleName())
        for item in (self.nav_head, self.space_head, self.summary, self.license_text):
            item.setVisible(not compact)
        for item in (*self.categories.values(), self.source_toggle, self.help_button):
            item.setText("" if compact else item.accessibleName())
        self.side.setFixedWidth(px(self, 72 if compact else 185))
        self.guide.setVisible(not compact)
        self.files.setVisible(not narrow)
        self.expressions.setText("表情" if compact else "表情差分")
        self.layers.setText("分层" if compact else "导出分层")
        self.browser.setMinimumWidth(round(276 * scale))
        self.refresh()

    def fit_grid(self):
        width = self.list.viewport().width()
        factor = {"compact": .82, "relaxed": 1.18}.get(self.options["density"], 1)
        unit = max(100, round(px(self, 146) * factor))
        self.delegate.row_height = max(self.list.fontMetrics().height() * 2 + 16,
                                       round(px(self, 63) * factor))
        if self.gallery:
            cols = max(1, (width + unit // 3) // unit)
            cell = max(1, (width - 2) // cols)
            height = min(round(cell * 1.22), int(unit * 1.55))
            size = QSize(cell, max(height, self.delegate.row_height * 2))
            if self.list.gridSize() != size:
                self.list.setGridSize(size)
        self.list.doItemsLayout()
        self.schedule_icons()

    def set_thumb_mode(self, mode):
        self.thumb_mode = mode
        self.active_preview = None
        self.filter_names()

    def update_records(self):
        self.records = {}
        if self.root and self.out.text().strip():
            try:
                job = Job(self.root, Path(self.out.text().strip().strip('"')).expanduser(),
                          (), asset_kind=self.asset_kind)
                self.records = Receipts(job).rows
            except (OSError, ValueError, sqlite3.Error):
                pass
        for name, item in self.items.items():
            item.setData(KEY + 2, self.record_label(name))

    def record_label(self, name):
        if name not in self.records:
            return "未记录"
        return "已导出" if self.records[name] else "待重试"

    def focus_search(self):
        self.search.setFocus()
        self.search.selectAll()

    def enter(self, kind):
        if self.root and self.workspace.currentIndex() == 0:
            self.workspace.setCurrentIndex(1)
            self.dock.show()
            self.balance()
            self.resize_timer.start()
        self.asset_kind = kind
        self.records = {}
        self.receipt_timer.start()
        self.categories[kind].setChecked(True)
        self.title.setText({"spine": "Spine", "live2d": "Live2D"}.get(kind, CATEGORIES[kind][0]))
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
        if self.isVisible() and self.gallery != (view == 1) and self.options["animations"]:
            self.transition.stop()
            self.transition.start()
        self.gallery = view == 1
        self.views.button(view).setChecked(True)
        self.delegate.gallery = self.gallery
        self.list.setViewMode(QListView.ViewMode.IconMode if self.gallery else QListView.ViewMode.ListMode)
        # Reserve the scrollbar gutter. Otherwise a nearly full last row
        # changes the viewport width and can cause a repeating reflow.
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn if self.gallery
                                             else Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.list.setMovement(QListView.Movement.Static)
        self.list.setWrapping(self.gallery)
        if not self.gallery:
            self.list.setGridSize(QSize())
        self.canvas.set_gallery(self.gallery)
        self.manual_split = False
        self.balance()
        self.fit_grid()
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
                    item.setData(KEY + 2, self.record_label(name))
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
        if focus:
            self.list.scrollToItem(focus)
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

        asmr = bool(name and name.casefold().endswith("_asmr"))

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
        if name is None and self.list.currentItem() is not None:
            name = self.list.currentItem().data(KEY)
        if not self.root or not name:
            self.active_preview = None
            self.canvas.clear()
            return
        request = self.root, self.asset_kind, name
        if self.active_preview == request:
            return
        self.active_preview = request
        self.canvas.show_asset(*request)

        def show(image, source):
            if self.active_preview == request and not self.close_pending:
                self.canvas.show_thumb(image)

        self.thumbnails.request(self.root, name, self.thumb_mode, show)

    def eventFilter(self, obj, event):
        if obj is self.list.viewport() and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            if hasattr(self, "resize_timer"):
                self.resize_timer.start()
        return super().eventFilter(obj, event)

    def schedule_icons(self, *_):
        if hasattr(self, "icon_timer"):
            self.icon_timer.start()

    def load_visible_icons(self):
        if not self.root or not self.list.isVisible() or self.close_pending:
            return
        viewport = self.list.viewport()
        grid = self.list.viewMode() == QListView.ViewMode.IconMode
        xs = range(9, viewport.width(), 54) if grid else (9, max(9, viewport.width() // 2))
        ys = range(2, viewport.height(), 35 if grid else 20)
        rows = {self.list.indexAt(QPoint(x, y)).row() for x in xs for y in ys}
        generation = self.list_generation
        keep = {self.list.item(i).data(KEY) for i in rows if i >= 0}
        for old in self.icon_requests - keep:
            self.items[old].setData(KEY + 1, None)
        self.icon_requests.intersection_update(keep)
        for row in sorted(rows):
            if row < 0:
                continue
            name = self.list.item(row).data(KEY)
            if name in self.icon_requests:
                continue
            self.icon_requests.add(name)

            def show(image, _source, name=name):
                if generation == self.list_generation and not self.close_pending and name in self.icon_requests:
                    if image.isNull():
                        self.icon_requests.discard(name)
                    else:
                        self.items[name].setData(KEY + 1, image)

            self.thumbnails.request(self.root, name, "card" if grid and self.thumb_mode == "portrait" else "icon", show)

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
        self.intro.setText("正在识别资源目录和原始 APK…")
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
            self.source_bar.show()
            self.set_source_status("识别失败", "error", detail)
            if self.root is None:
                self.intro.setText(detail)
            self.refresh()
            return
        root, catalogs = worker.value
        old_default = str(self.root.parent / "还原输出") if self.root else ""
        self.active_preview = None
        self.canvas.clear()
        self.thumbnails.reset()
        self.source_bar.hide()
        self.summary.setText(f"本地资源已就绪\n{sum(map(len, catalogs.values())):,} 项资源")
        self.source_toggle.setToolTip(str(root))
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
        self.pick_folder.setEnabled(not active)
        self.pick_mumu.setEnabled(not active)
        self.welcome_browse.setEnabled(not active)
        self.settings_button.setEnabled(not active)
        self.source_toggle.setEnabled(not active)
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
        self.library_count.setText(f"{len(self.names):,}" if self.root else "")
        if self.root and self.selection.query:
            self.library_count.setText(f"{len(self.items):,} / {len(self.names):,}")
        self.match_count.setText(f"已选 {choices}")
        self.match_count.setToolTip(f"{len(self.items)} 项匹配")
        self.export_button.setText(f"导出所选 {choices} 项" if choices else "导出所选")
        self.export_button.setEnabled(ready and not active and bool(choices) and has_output)
        self.check_selected.setEnabled(bool(choices))
        self.check_menu.setEnabled(ready and not active and bool(self.names) and has_output)
        count = self.queue.count
        self.queue_button.setText(("" if self.width() < px(self, 1150) else "导出队列") + (f" {count}" if count and self.width() >= px(self, 1150) else ""))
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
        self.receipt_timer.start()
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
            self.list_generation += 1
            self.search_timer.stop()
            self.icon_timer.stop()
            self.receipt_timer.stop()
            self.resize_timer.stop()
            self.canvas.shutdown()
            self.thumbnails.close()
            event.accept()


def gui():
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    window = Window()
    window.show()
    return app.exec()
