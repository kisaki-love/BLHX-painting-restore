"""Desktop resource comparison, local snapshots and MuMu transfers."""
from collections import Counter
from pathlib import Path
import json
import re

from PySide6.QtCore import QSettings, QTimer, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFormLayout, QFrame, QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QMessageBox, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .fluent import icon
from .desktop_style import px
from .settings import preferences
from .sync.mumu import Manager, discover
from .sync.transfer import apply, history, plan, package_path


PAGE_SIZE = 250


def _group(name):
    folder, _, leaf = name.partition("/")
    if folder in {"painting", "paintingface", "live2d", "spinepainting", "live2dmask"}:
        return re.sub(r"(_tex|_res|_rw|_bj\d*|_n)+$", "", leaf)
    return folder


def _label(text, role="muted"):
    label = QLabel(text, objectName=role)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def _button(caption, symbol, action, role="secondary"):
    button = QPushButton(caption, objectName=role)
    button.setIcon(icon(symbol, "#ffffff" if role == "primary" else None))
    button.setAutoDefault(False)
    button.clicked.connect(action)
    return button


class DetectionDialog(QDialog):
    def __init__(self, parent, worker_class, title, symbol, hint):
        super().__init__(parent)
        self.worker_class = worker_class
        self.worker = self.pending = self.synced = None
        self.inputs = []
        self.rows = {}
        self.page = 0
        self.matches = []
        self.setWindowTitle(title)
        screen = self.screen().availableGeometry()
        self.resize(min(px(self, 888), int(screen.width() * .94)),
                    min(px(self, 788 if symbol == "sync" else 644), int(screen.height() * .91)))
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        self.content = QVBoxLayout(page)
        pad = px(self, 20)
        self.content.setContentsMargins(pad, pad, pad, px(self, 12))
        self.content.setSpacing(px(self, 12))
        head = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icon(symbol).pixmap(px(self, 26)))
        head.addWidget(mark)
        head.addWidget(_label(title, "pageHeading"), 1)
        self.content.addLayout(head)
        self.content.addWidget(_label(hint))
        self.form_card = QFrame(objectName="card")
        self.form_box = QVBoxLayout(self.form_card)
        self.form_box.setContentsMargins(16, 14, 16, 14)
        self.form = QFormLayout()
        self.form.setHorizontalSpacing(16)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form_box.addLayout(self.form)
        self.content.addWidget(self.form_card)
        scroll.setWidget(page)
        outer.addWidget(scroll, 1)
        bottom = QFrame(objectName="commandBar")
        self.actions = QHBoxLayout(bottom)
        self.actions.setContentsMargins(pad, 10, pad, 12)
        outer.addWidget(bottom)

    def path_field(self, title, value):
        edit = QLineEdit(value)
        edit.setAccessibleName(title)
        edit.setPlaceholderText("选择或粘贴目录")
        edit.setClearButtonEnabled(True)
        edit.setMinimumWidth(px(self, 100))
        edit.textChanged.connect(self.invalidate)

        def choose():
            text = QFileDialog.getExistingDirectory(self, title, edit.text())
            if text:
                edit.setText(text)

        row = QHBoxLayout()
        row.setSpacing(px(self, 8))
        browse = _button("浏览", "folder", choose)
        row.addWidget(edit, 1)
        row.addWidget(browse)
        self.form.addRow(title, row)
        self.inputs.extend([edit, browse])
        return edit

    def results_panel(self, caption, symbol, method, states):
        self.status = _label("等待检测", "sectionHeading")
        self.content.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setAccessibleName("任务进度")
        self.bar.setTextVisible(False)
        self.bar.setRange(0, 0)
        self.bar.hide()
        self.content.addWidget(self.bar)
        panel = QFrame(objectName="panel")
        box = QVBoxLayout(panel)
        box.setContentsMargins(14, 12, 14, 12)
        filters = QHBoxLayout()
        self.search = QLineEdit(placeholderText="搜索资源名或路径")
        self.search.setAccessibleName("搜索检测结果")
        self.search.addAction(icon("search"), QLineEdit.ActionPosition.LeadingPosition)
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.render)
        self.kind = QComboBox()
        self.kind.setAccessibleName("筛选变化类型")
        self.kind.addItems(["全部变化", *states])
        self.kind.currentIndexChanged.connect(self.render)
        filters.addWidget(self.search, 1)
        filters.addWidget(self.kind)
        box.addLayout(filters)
        self.stack = QStackedWidget()
        self.empty = _label("选择目录后，点击「检测更新」查看文件变化。")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.stack.addWidget(self.empty)
        self.details = QTreeWidget()
        self.details.setRootIsDecorated(False)
        self.details.setUniformRowHeights(True)
        self.details.setAccessibleName("资源变化明细")
        self.details.setHeaderLabels(("变化", "资源组", "文件路径"))
        self.details.header().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.details.header().resizeSection(1, px(self, 164))
        self.details.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.details.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.details.setToolTip("选中后按 Ctrl+C 复制路径。过滤只影响显示。")
        copy = QShortcut(QKeySequence.StandardKey.Copy, self.details)
        copy.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        copy.activated.connect(self.copy_paths)
        self.stack.addWidget(self.details)
        self.stack.setMinimumHeight(px(self, 138))
        self.stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        box.addWidget(self.stack, 1)
        nav = QHBoxLayout()
        self.match = _label("")
        nav.addWidget(self.match, 1)
        self.prev = _button("上一页", "left", lambda: self.show_page(self.page - 1), "quiet")
        self.next = _button("下一页", "right", lambda: self.show_page(self.page + 1), "quiet")
        nav.addWidget(self.prev)
        nav.addWidget(self.next)
        box.addLayout(nav)
        self.content.addWidget(panel, 1)
        self.actions.addStretch()
        self.close_btn = _button("关闭", "close", self.reject, "quiet")
        self.detect_btn = _button("检测更新", "search", self.detect)
        self.apply_btn = _button(caption, symbol, method, "primary")
        self.apply_btn.setEnabled(False)
        self.inputs.extend((self.detect_btn, self.apply_btn))
        for button in (self.close_btn, self.detect_btn, self.apply_btn):
            self.actions.addWidget(button)
        self.render()

    def copy_paths(self):
        paths = [row.text(2) for row in self.details.selectedItems()]
        if paths:
            QApplication.clipboard().setText("\n".join(paths))

    def render(self, *_):
        query = self.search.text().strip().casefold()
        kind = self.kind.currentText() if self.kind.currentIndex() > 0 else ""
        self.matches = [n for n, v in self.rows.items()
                        if (not kind or kind == v) and (not query or query in n.casefold())]
        self.groups = Counter(_group(n) for n in self.matches)
        self.show_page(0)

    def show_page(self, page):
        count = len(self.matches)
        self.page = max(0, min(page, (count - 1) // PAGE_SIZE))
        start = self.page * PAGE_SIZE
        self.details.clear()
        items = []
        for name in self.matches[start:start + PAGE_SIZE]:
            group = _group(name)
            item = QTreeWidgetItem((self.rows[name], group, name))
            symbol, color = {
                "新增": ("plus", "#169667"), "修复": ("retry", "#c27125"),
                "保留": ("minus", None), "移除": ("minus", "#ca5e50"),
            }.get(self.rows[name], ("update", None))
            item.setIcon(0, icon(symbol, color))
            item.setToolTip(1, group)
            item.setToolTip(2, name)
            items.append(item)
        self.details.addTopLevelItems(items)
        self.stack.setCurrentWidget(self.details if items else self.empty)
        if not items:
            if self.rows:
                self.empty.setText("没有匹配项，请调整关键词或变化类型。")
            elif self.pending:
                self.empty.setText("尚无变化记录。可保存当前快照。" if hasattr(self.pending, "previous")
                                   else "本地资源已是最新。")
            else:
                self.empty.setText("选择目录后，点击「检测更新」查看文件变化。")
        self.prev.setVisible(count > PAGE_SIZE)
        self.next.setVisible(count > PAGE_SIZE)
        self.prev.setEnabled(start > 0)
        self.next.setEnabled(start + PAGE_SIZE < count)
        if count:
            self.match.setText(f"显示 {start + 1:,}–{start + len(items):,} / {count:,} 项 · {len(self.groups):,} 组")
            self.match.setToolTip(" · ".join(f"{k} ×{v}" for k, v in self.groups.most_common(40)))
        else:
            self.match.clear()
            self.match.setToolTip("")

    def invalidate(self, *_):
        self.pending = None
        self.apply_btn.setEnabled(False)
        self.rows = {}
        self.search.clear()
        self.kind.setCurrentIndex(0)
        self.render()
        self.status.setText("等待检测")
        if hasattr(self, "log"):
            self.log.setCurrentIndex(0)

    def run(self, action, success):
        if self.worker:
            return
        for widget in self.inputs:
            widget.setEnabled(False)
        self.close_btn.setText("取消任务")
        self.status.setText("正在读取数据…")
        self.bar.show()
        self.worker = self.worker_class(action, self)
        self.success = success
        self.worker.update.connect(self.progress)
        self.worker.finished.connect(self.task_finished)
        self.worker.start()

    def progress(self, text):
        self.status.setText(text)
        match = re.search(r"(\d+)/(\d+)", text)
        if match and int(match[2]):
            self.bar.setRange(0, int(match[2]))
            self.bar.setValue(int(match[1]))
        else:
            self.bar.setRange(0, 0)

    def task_finished(self):
        w = self.worker
        self.worker = None
        w.deleteLater()
        self.bar.hide()
        self.bar.setRange(0, 0)
        self.close_btn.setText("关闭")
        for widget in self.inputs:
            widget.setEnabled(True)
        if w.error:
            self.invalidate()
            self.status.setText(w.error)
        else:
            self.success(w.value)
        self.apply_btn.setEnabled(self.pending is not None)

    def reject(self):
        if self.worker:
            self.worker.stop.set()
            self.status.setText("正在等待当前操作结束…")
        else:
            super().reject()

    def closeEvent(self, event):
        if self.worker:
            self.reject()
            event.ignore()
        else:
            super().closeEvent(event)


class SyncDialog(DetectionDialog):
    def __init__(self, parent, worker_class, source):
        super().__init__(parent, worker_class, "MuMu 同步与更新检测", "sync",
                         "先在游戏内完成更新。同步会保留本地独有文件，搜索和筛选只改变显示范围。")
        self.settings = QSettings("PaintingRestore", "MuMu")
        defaults = preferences()
        self.location = self.path_field("MuMu 安装目录", self.settings.value("location", "") or discover())
        self.location.textChanged.connect(lambda: self.instances.clear())
        self.target = self.path_field("本机游戏包目录", str(package_path(source)) if source else
                                      self.settings.value("package", ""))
        self.instances = QComboBox()
        self.instances.setAccessibleName("MuMu 模拟器实例")
        self.instances.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.instances.setMinimumContentsLength(8)
        self.instances.currentIndexChanged.connect(self.invalidate)
        line = QHBoxLayout()
        line.setSpacing(px(self, 8))
        line.addWidget(self.instances, 1)
        self.inputs.append(self.instances)
        for title, action, symbol in [("刷新实例", self.refresh, "refresh"), ("启动实例", self.launch, "play")]:
            btn = _button(title, symbol, action)
            line.addWidget(btn)
            self.inputs.append(btn)
        self.form.addRow("模拟器实例", line)
        options = QGridLayout()
        options.setHorizontalSpacing(18)
        self.full = QCheckBox("完整 AssetBundles")
        self.apk = QCheckBox("同步原始 APK")
        self.verify = QCheckBox("逐文件校验（较慢）")
        self.after_sync = QCheckBox("同步后提示增量导出")
        self.full.setToolTip("取消后只同步工具相关资源")
        self.after_sync.setToolTip("同步完成后，提示增量导出当前分类")
        self.verify.setToolTip("文件大小未变但怀疑有损坏时，重新校验文件内容")
        for i, (cb, key) in enumerate(((self.full, "fullSync"), (self.apk, "syncApk"),
                                        (self.verify, "verify"), (self.after_sync, "afterSync"))):
            cb.setChecked(defaults[key])
            if cb is not self.after_sync:
                cb.toggled.connect(self.invalidate)
            self.inputs.append(cb)
            options.addWidget(cb, i // 2, i % 2)
        self.form.addRow("同步选项", options)
        self.log = QComboBox()
        self.log.setAccessibleName("最近同步记录")
        self.log.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.log.setMinimumContentsLength(8)
        self.log.setToolTip("查看最近 20 次同步记录；查看历史后请重新检测再同步。")
        self.log.activated.connect(self.show_history)
        if px(self, 620) > min(self.width(), 820):
            # Keep actions reachable even when UI scale is doubled on a small screen.
            self.form.addRow("历史记录", self.log)
        else:
            self.actions.addWidget(self.log, 1)
        self.inputs.append(self.log)
        self.results_panel("同步并识别", "sync", self.transfer, ["新增", "更新", "修复", "保留"])
        self.target.textChanged.connect(self.reload_history)
        self.reload_history()
        QTimer.singleShot(0, self.refresh)

    def reload_history(self, *_):
        self.log.clear()
        self.log.addItem(icon("history"), "最近同步记录")
        try:
            for date, summary, rows in history(package_path(self.target.text())):
                self.log.addItem(date, (summary, rows))
        except Exception as exc:
            self.status.setText(str(exc))

    def show_history(self, index):
        item = self.log.itemData(index)
        if item:
            self.invalidate()
            self.log.setCurrentIndex(index)
            self.status.setText(item[0])
            self.rows = json.loads(item[1])
            self.render()

    def refresh(self):
        path = self.location.text()
        self.invalidate()
        self.instances.clear()
        if not path.strip() or not any((Path(path) / sub / "MuMuManager.exe").is_file()
                                       for sub in ("", "nx_main")):
            self.status.setText("未检测到 MuMu。可手动选择安装目录，或关闭此窗口使用「本地更新检测」和本地导出。")
            return
        self.run(lambda emit, stop: Manager(path).instances(), self.populate)

    def populate(self, instances):
        for row in instances:
            status = "运行中" if row.get("is_android_started") else "未启动"
            self.instances.addItem(f"{row['index']} · {row.get('name', '')} · {status}", str(row["index"]))
        index = self.instances.findData(self.settings.value("index", ""))
        if index >= 0:
            self.instances.setCurrentIndex(index)
        self.status.setText("选择已安装碧蓝航线国服的实例，点击检测更新。" if instances else "未找到实例")

    def launch(self):
        path, index = self.location.text(), self.instances.currentData()
        if index is not None:
            self.run(lambda emit, stop: Manager(path).launch(index),
                     lambda _: self.status.setText("启动请求已发送，请等 Android 就绪后刷新实例。"))

    def detect(self):
        path, index = self.location.text(), self.instances.currentData()
        if index is None:
            self.refresh()
            return
        self.invalidate()
        target = self.target.text()
        flags = self.full.isChecked(), self.apk.isChecked(), self.verify.isChecked()

        def inspect(emit, stop):
            package = package_path(target)
            device = Manager(path).connect(index, stop)
            return plan(device, package, *flags, emit, stop)

        def ready(result):
            self.settings.setValue("location", path)
            self.settings.setValue("index", index)
            self.settings.setValue("package", str(result.package))
            self.pending = result
            versions = []
            for key, raw in sorted(result.metadata.items()):
                if key.startswith("version-") and raw != result.old.get(key):
                    versions.append(key[8:-4] + " " + raw.decode("utf8", "replace").strip())
            self.status.setText(result.summary() + ("\n分类版本变化：" + "、".join(versions) if versions else ""))
            self.rows = {n: info[0] for n, info in result.changes.items()}
            self.rows.update(dict.fromkeys(result.removed, "保留"))
            self.render()
        self.run(inspect, ready)

    def transfer(self):
        result = self.pending
        if not result:
            return
        if QMessageBox.question(self, "确认同步", result.summary() + f"\n\n目标：{result.package}\n"
                                "将替换有差异的同名文件，保留本地独有文件。请暂停其他程序对该目录的写入。"
                                ) != QMessageBox.StandardButton.Yes:
            return
        path, index = self.location.text(), self.instances.currentData()

        def transfer(emit, stop):
            device = Manager(path).connect(index, stop)
            apply(device, result, emit, stop)
            return result.package

        def complete(package):
            self.synced = package
            self.accept()
        self.run(transfer, complete)


class LocalDialog(DetectionDialog):
    def __init__(self, parent, worker_class, source):
        super().__init__(parent, worker_class, "本地更新检测", "update",
                         "无需模拟器。替换资源前保存快照，替换后选择同一目录检测。"
                         "比较文件大小、时间和 APK 内置资源校验值，不改动游戏文件。")
        self.target = self.path_field("本地资源", source)
        self.target.setPlaceholderText("选择游戏包、files 或 AssetBundles 目录")
        self.target.returnPressed.connect(self.detect)
        self.results_panel("保存当前快照", "save", self.save, ["新增", "修改", "移除"])

    def detect(self):
        from .sync.local import compare
        folder = self.target.text().strip().strip('"')
        self.invalidate()


        def ready(result):
            self.pending = result
            self.status.setText(result.summary())
            self.rows = result.changes
            self.render()
        self.run(lambda emit, stop: compare(folder, emit, stop), ready)

    def save(self):
        snapshot = self.pending
        if not snapshot:
            return
        if snapshot.previous and QMessageBox.question(
                self, "更新比较基准", "保存后，下次将与本次扫描的资源比较。确定替换上次快照？"
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            snapshot.save()
        except OSError as exc:
            self.status.setText(str(exc))
            return
        self.apply_btn.setEnabled(False)
        self.status.setText("快照已保存。替换本地文件后再次检测即可查看变化。")
