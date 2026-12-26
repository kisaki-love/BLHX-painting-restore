"""MuMu resource inspection and synchronization dialog."""
from collections import Counter
from pathlib import Path
import json
import re

from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QPushButton,
                               QVBoxLayout, QProgressBar, QMessageBox)

from .sync.mumu import Manager, discover
from .sync.transfer import apply, history, plan, package_path


def describe(changes, query):
    rows = []
    groups = Counter()
    for name, state in changes.items():
        folder, _, leaf = name.partition("/")
        if query.casefold() not in name.casefold():
            continue
        if folder in {"painting", "paintingface", "live2d", "spinepainting", "live2dmask"}:
            key = re.sub(r"(_tex|_res|_rw|_bj\d*|_n)+$", "", leaf)
        else:
            key = folder
        groups[key] += 1
        if len(rows) < 500:
            rows.append(f"{state}    {name}")
    summary = "  ·  ".join(f"{k} ×{v}" for k, v in groups.most_common(40))
    total = sum(groups.values())
    return (f"匹配 {total:,} 个文件" + ("，仅列前 500 个，可继续搜索" if total > 500 else "")
            + "\n" + summary + "\n\n" + "\n".join(rows))


class DetectionDialog(QDialog):
    def render(self, *_):
        self.details.setPlainText(describe(self.rows, self.search.text()))

    def run(self, action, success):
        if self.worker:
            return
        for widget in self.inputs:
            widget.setEnabled(False)
        self.close_btn.setText("取消任务")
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
        super().__init__(parent)
        self.worker_class = worker_class
        self.settings = QSettings("PaintingRestore", "MuMu")
        self.worker = self.pending = self.synced = None
        self.rows = {}
        self.setWindowTitle("MuMu 同步与更新检测")
        self.resize(790, 610)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.inputs = []

        def path_field(title, value):
            row = QHBoxLayout()
            edit = QLineEdit(value)
            browse = QPushButton("浏览…")
            def choose():
                text = QFileDialog.getExistingDirectory(self, title, edit.text())
                if text:
                    edit.setText(text)
            browse.clicked.connect(choose)
            edit.textChanged.connect(self.invalidate)
            row.addWidget(edit, 1)
            row.addWidget(browse)
            form.addRow(title, row)
            self.inputs.extend([edit, browse])
            return edit

        self.location = path_field("MuMu 安装目录", self.settings.value("location", "") or discover())
        self.location.textChanged.connect(lambda: self.instances.clear())
        self.target = path_field("本机游戏包目录", str(package_path(source)) if source else
                                 self.settings.value("package", ""))
        self.instances = QComboBox()
        self.instances.currentIndexChanged.connect(self.invalidate)
        line = QHBoxLayout()
        line.addWidget(self.instances, 1)
        self.inputs.append(self.instances)
        for title, action in [("刷新实例", self.refresh), ("启动实例", self.launch)]:
            btn = QPushButton(title)
            btn.clicked.connect(action)
            line.addWidget(btn)
            self.inputs.append(btn)
        form.addRow("模拟器", line)
        choices = QHBoxLayout()
        self.full = QCheckBox("完整 AssetBundles")
        self.apk = QCheckBox("同步原始 APK")
        self.verify = QCheckBox("逐文件校验（较慢）")
        self.full.setChecked(True)
        self.apk.setChecked(True)
        for cb in (self.full, self.apk, self.verify):
            choices.addWidget(cb)
            cb.toggled.connect(self.invalidate)
            self.inputs.append(cb)
        layout.addLayout(choices)
        self.after_sync = QCheckBox("同步完成后，提示增量导出当前分类")
        self.after_sync.setChecked(True)
        self.inputs.append(self.after_sync)
        layout.addWidget(self.after_sync)
        tip = QLabel("默认同步完整资源和原始 APK。只需工具相关资源时，可取消「完整 AssetBundles」。同步会保留本地独有文件。")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.status = QLabel("等待检测")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        layout.addWidget(self.bar)
        self.search = QLineEdit(placeholderText="过滤资源路径，例如 painting/、live2d/ 或角色名")
        self.search.textChanged.connect(self.render)
        layout.addWidget(self.search)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.log = QComboBox()
        self.log.activated.connect(self.show_history)
        actions.addWidget(self.log, 1)
        self.inputs.append(self.log)
        self.target.textChanged.connect(self.reload_history)
        for text, method in [("检测更新", self.detect), ("同步并识别", self.transfer), ("关闭", self.reject)]:
            btn = QPushButton(text)
            btn.clicked.connect(method)
            btn.setAutoDefault(False)
            actions.addWidget(btn)
            self.inputs.append(btn)
        self.detect_btn, self.apply_btn, self.close_btn = self.inputs[-3:]
        self.apply_btn.setEnabled(False)
        self.inputs.pop()
        self.reload_history()
        QTimer.singleShot(0, self.refresh)

    def invalidate(self, *_):
        self.pending = None
        self.apply_btn.setEnabled(False)
        self.rows = {}
        self.details.clear()
        self.status.setText("请重新检测")
        self.log.setCurrentIndex(0)

    def reload_history(self, *_):
        self.log.clear()
        self.log.addItem("最近同步记录")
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
        self.search.clear()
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
        super().__init__(parent)
        self.worker_class = worker_class
        self.worker = self.pending = None
        self.rows = {}
        self.setWindowTitle("本地更新检测")
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        line = QHBoxLayout()
        self.target = QLineEdit(source)
        self.target.setPlaceholderText("选择游戏包、files 或 AssetBundles 目录")
        browse = QPushButton("选择目录…")
        browse.clicked.connect(self.browse)
        line.addWidget(self.target, 1)
        line.addWidget(browse)
        layout.addLayout(line)
        tip = QLabel("无需模拟器。请在替换资源前保存快照，替换后选择相同目录检测。"
                     "按文件大小、时间和 APK 内置资源校验值比较，不改动游戏文件。")
        tip.setWordWrap(True)
        layout.addWidget(tip)
        self.status = QLabel("等待检测")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.hide()
        layout.addWidget(self.bar)
        self.search = QLineEdit(placeholderText="按路径或名称过滤变化")
        self.search.textChanged.connect(self.render)
        layout.addWidget(self.search)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)
        actions = QHBoxLayout()
        actions.addStretch()
        buttons = []
        for title, method in [("检测更新", self.detect), ("保存当前快照", self.save), ("关闭", self.reject)]:
            btn = QPushButton(title)
            btn.setAutoDefault(False)
            btn.clicked.connect(method)
            actions.addWidget(btn)
            buttons.append(btn)
        layout.addLayout(actions)
        self.detect_btn, self.apply_btn, self.close_btn = buttons
        self.inputs = [self.target, browse, self.detect_btn, self.apply_btn]
        self.apply_btn.setEnabled(False)
        self.target.textChanged.connect(self.invalidate)
        self.target.returnPressed.connect(self.detect)

    def browse(self):
        path = QFileDialog.getExistingDirectory(self, "选择本地资源目录", self.target.text())
        if path:
            self.target.setText(path)

    def invalidate(self, *_):
        self.rows = {}
        self.pending = None
        self.apply_btn.setEnabled(False)
        self.details.clear()
        self.status.setText("等待检测")

    def detect(self):
        from .sync.local import compare
        folder = self.target.text().strip().strip('"')
        self.invalidate()
        self.search.clear()
        self.status.setText("正在扫描本地资源…")

        def ready(result):
            self.pending = result
            self.status.setText(result.summary())
            self.rows = result.changes
            if result.previous is not None:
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
