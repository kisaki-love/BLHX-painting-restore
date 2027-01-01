"""Persistent export history and controls for the desktop workbench."""
from collections import Counter
from dataclasses import replace

from PySide6.QtCore import QEvent, Qt, Signal, QUrl
from PySide6.QtGui import QDesktopServices, QFont
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QHBoxLayout, QLabel, QMenu,
    QPlainTextEdit, QProgressBar, QPushButton, QSizePolicy, QSplitter,
    QStackedWidget, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from .fluent import icon
from .tasks import Event, Result


JOB_ROLE = int(Qt.ItemDataRole.UserRole)
RESULT_ROLE = JOB_ROLE + 1
SUMMARY_ROLE = JOB_ROLE + 2
RETRYABLE = {"失败", "部分完成", "取消"}
STATUS_ORDER = ("成功", "已导出（有说明）", "已跳过", "部分完成", "失败", "取消")


class ExportQueue(QFrame):
    cancelRequested = Signal()
    retryRequested = Signal(object)
    historyChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("queue")
        self._batch = None
        self._rows = {}
        self._cancelling = False
        self._count = 0
        self._issues = []
        self._issue_index = -1

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 8, 16, 12)
        layout.setSpacing(6)

        header = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icon("queue").pixmap(20))
        header.addWidget(mark)
        heading = QLabel("导出队列")
        heading.setObjectName("sectionHeading")
        self.stage = QLabel()
        self.stage.setObjectName("muted")
        self.stage.setTextFormat(Qt.TextFormat.PlainText)
        self.stage.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.completed = QLabel()
        self.completed.setObjectName("sectionHeading")
        self.issue_button = QPushButton("需关注", objectName="quiet")
        self.issue_button.setIcon(icon("filter"))
        self.issue_button.setToolTip("逐个查看有说明、失败、部分完成或取消的条目")
        self.issue_button.clicked.connect(self._next_issue)
        self.issue_button.setEnabled(False)
        self.cancel_button = QPushButton("取消本批")
        self.cancel_button.setIcon(icon("close"))
        self.cancel_button.setObjectName("secondary")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        header.addWidget(heading)
        header.addWidget(self.stage, 1)
        header.addWidget(self.completed)
        header.addWidget(self.issue_button)
        header.addWidget(self.cancel_button)
        collapse = QPushButton(objectName="quiet")
        collapse.setIcon(icon("down"))
        collapse.setToolTip("收起队列，不会取消正在进行的任务")
        collapse.setAccessibleName("收起队列")
        collapse.clicked.connect(self.hide)
        header.addWidget(collapse)
        layout.addLayout(header)

        self.progress = QProgressBar()
        self.progress.setObjectName("queueProgress")
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(6)
        self.progress.setAccessibleName("当前批次进度")
        layout.addWidget(self.progress)

        self.tree = QTreeWidget()
        self.tree.setObjectName("queueHistory")
        self.tree.setHeaderLabels(("资源 / 批次", "状态", "当前阶段"))
        self.tree.setUniformRowHeights(True)
        self.tree.setAllColumnsShowFocus(True)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.tree.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.tree.currentItemChanged.connect(self._selection_changed)
        self.tree.itemDoubleClicked.connect(self._double_clicked)

        empty = QLabel("暂无任务。选择资源后，可在这里跟踪导出进度。")
        empty.setWordWrap(True)
        empty.setObjectName("muted")
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.history = QStackedWidget()
        self.history.addWidget(empty)
        self.history.addWidget(self.tree)

        detail = QWidget()
        detail.setObjectName("queueDetailPane")
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(4, 0, 0, 0)
        detail_layout.setSpacing(5)
        self.details = QPlainTextEdit()
        self.details.setObjectName("queueDetails")
        self.details.setAccessibleName("所选资源的导出详情")
        self.details.setReadOnly(True)
        self.details.setPlaceholderText("选择一项查看结果。")
        detail_layout.addWidget(self.details, 1)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.retry_button = QPushButton("重试此项")
        self.open_button = QPushButton("打开输出")
        self.retry_button.setIcon(icon("retry"))
        self.open_button.setIcon(icon("folder"))
        for button in (self.retry_button, self.open_button):
            button.setObjectName("secondary")
            button.setToolTip(button.text())
            button.setAccessibleName(button.text())
            button.setEnabled(False)
            actions.addWidget(button)
        actions.addStretch(1)
        detail_layout.addLayout(actions)
        self.retry_button.clicked.connect(self._retry)
        self.open_button.clicked.connect(self._open)

        body = QSplitter(Qt.Orientation.Horizontal)
        body.setObjectName("queueBody")
        body.setChildrenCollapsible(False)
        body.addWidget(self.history)
        body.addWidget(detail)
        body.setStretchFactor(0, 3)
        body.setStretchFactor(1, 2)
        body.setSizes((480, 320))
        body.setMinimumHeight(110)
        self.history.setMinimumWidth(140)
        self.history.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        detail.setMinimumWidth(160)
        detail.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.detail_pane = detail
        detail.installEventFilter(self)
        layout.addWidget(body, 1)
        self.setMinimumHeight(190)
        self.setMaximumHeight(316)

    def eventFilter(self, obj, event):
        if obj is self.detail_pane and event.type() == QEvent.Type.Resize:
            controls = (self.retry_button, self.open_button)
            needed = sum(b.fontMetrics().horizontalAdvance(b.accessibleName()) + 62 for b in controls)
            for button in controls:
                button.setText(button.accessibleName() if obj.width() >= needed else "")
        return super().eventFilter(obj, event)

    @property
    def count(self):
        return self._count

    @property
    def batch_active(self):
        return self._batch is not None

    def _set_stage(self, text):
        if self.stage.text() != text:
            self.stage.setText(text)
            self.stage.setToolTip(text)

    def _set_progress(self, count):
        count = min(count, self.progress.maximum())
        if self.progress.value() != count:
            self.progress.setValue(count)
        text = f"{count} / {self.progress.maximum()}"
        if self.completed.text() != text:
            self.completed.setText(text)

    def begin(self, job, title):
        previous = self.tree.topLevelItem(0)
        if previous is not None:
            previous.setExpanded(False)
        batch = QTreeWidgetItem((f"{title} · {len(job.names)} 项", "处理中"))
        font = QFont(self.tree.font())
        font.setBold(True)
        batch.setFont(0, font)
        batch.setData(0, JOB_ROLE, job)
        batch.setIcon(0, icon(job.asset_kind))
        self._batch = batch
        self._rows = {name: QTreeWidgetItem((name, "等待中")) for name in job.names}
        batch.addChildren(list(self._rows.values()))
        self.tree.insertTopLevelItem(0, batch)
        self._count += len(self._rows)
        self.history.setCurrentWidget(self.tree)
        batch.setExpanded(True)
        self.tree.setCurrentItem(next(iter(self._rows.values()), batch))
        self._cancelling = False
        self.cancel_button.setText("取消本批")
        self.cancel_button.setEnabled(True)
        self.progress.setMaximum(len(job.names))
        self._set_progress(0)
        self._set_stage("正在准备任务…")
        self._selection_changed()
        self.historyChanged.emit()

    def update(self, event=None):
        if not isinstance(event, Event):
            return super().update() if event is None else super().update(event)
        if not self.batch_active:
            return
        row = self._rows.get(event.name)
        if row is None:
            return
        self._set_progress(event.done)
        if not self._cancelling:
            self._set_stage(f"{event.name} · {event.stage}")
        if event.result is not None:
            self._record(row, event.result)
        elif row.text(1) != "处理中":
            row.setText(1, "处理中")
            row.setIcon(1, icon("history"))
            if self.tree.currentItem() is row:
                self._selection_changed()
        if event.result is None:
            row.setText(2, event.stage)
            row.setToolTip(2, event.stage)

    def _record(self, row, result):
        if row.data(0, RESULT_ROLE) != result:
            row.setText(1, result.status)
            row.setText(2, result.stage)
            row.setToolTip(0, result.name)
            row.setToolTip(2, result.stage)
            if result.status in RETRYABLE or result.status == "已导出（有说明）":
                self._issues.append(row)
                self.issue_button.setEnabled(True)
                self.issue_button.setText(f"需关注 {len(self._issues)}")
                row.setIcon(1, icon("help", "#cb7128"))
            elif result.status == "已跳过":
                row.setIcon(1, icon("minus"))
            else:
                row.setIcon(1, icon("check", "#169667"))
            row.setData(0, RESULT_ROLE, result)
            if self.tree.currentItem() is row:
                self._selection_changed()

    def finish(self, results, error=""):
        if not self.batch_active:
            return
        for result in results or ():
            row = self._rows.get(result.name)
            if row is not None:
                self._record(row, result)

        counts = Counter()
        for name, row in self._rows.items():
            result = row.data(0, RESULT_ROLE)
            if result is None:
                cancelled = self._cancelling and not error
                result = Result(name, "取消" if cancelled else "失败", "尚未完成",
                                error or ("" if cancelled else "未能取得该项的处理结果。"))
                self._record(row, result)
            counts[result.status] += 1

        summary = " · ".join(f"{status} {counts[status]}" for status in STATUS_ORDER if counts[status])
        status = ("失败" if error else "已取消" if counts["取消"] else
                  "有问题" if counts["失败"] or counts["部分完成"] else "已完成")
        self._batch.setText(1, status)
        self._batch.setText(2, summary)
        self._batch.setToolTip(2, summary)
        self._batch.setData(0, SUMMARY_ROLE, "\n\n".join(filter(None, (summary, error))))
        if not error:
            self._set_progress(len(self._rows) - counts["取消"])
        self._set_stage(f"任务失败 · {error}" if error else summary)
        self._batch = None
        self._rows.clear()
        self._cancelling = False
        self.cancel_button.setText("取消本批")
        self.cancel_button.setEnabled(False)
        self._selection_changed()
        self.historyChanged.emit()

    def request_cancel(self):
        if self.batch_active:
            self._cancelling = True
            self.cancel_button.setText("正在取消…")
            self.cancel_button.setEnabled(False)
            self._set_stage("正在取消当前批次…")

    def _cancel(self):
        if self.batch_active and not self._cancelling:
            self.request_cancel()
            self.cancelRequested.emit()

    def _next_issue(self):
        if self._issues:
            self._issue_index = (self._issue_index + 1) % len(self._issues)
            row = self._issues[self._issue_index]
            row.parent().setExpanded(True)
            self.tree.setCurrentItem(row)
            self.tree.scrollToItem(row)

    def _selection_changed(self, *_):
        row = self.tree.currentItem()
        result = row.data(0, RESULT_ROLE) if row is not None else None
        if result is not None:
            lines = [f"{result.name} · {result.status} · {result.stage}"]
            if result.detail:
                lines.append(result.detail)
            if result.paths:
                lines.append("\n输出位置")
                lines.extend(str(path) for path in result.paths)
            text = "\n".join(lines)
        elif row is not None:
            summary = row.data(0, SUMMARY_ROLE)
            text = f"{row.text(0)} · {row.text(1)}"
            if summary:
                text += f"\n\n{summary}"
        else:
            text = ""
        if self.details.toPlainText() != text:
            self.details.setPlainText(text)
        self.open_button.setEnabled(bool(result and result.paths))
        self.retry_button.setEnabled(bool(result and result.status in RETRYABLE and not self.batch_active))

    def _double_clicked(self, row, _):
        if row.parent() is not None:
            self._open()

    def _retry(self):
        row = self.tree.currentItem()
        if self.retry_button.isEnabled() and row is not None:
            job = row.parent().data(0, JOB_ROLE)
            if job is not None:
                self.retryRequested.emit(replace(job, names=(row.text(0),)))

    def _open(self):
        row = self.tree.currentItem()
        result = row.data(0, RESULT_ROLE) if row is not None else None
        if result is None or not result.paths:
            return
        if len(result.paths) == 1:
            self._open_path(result.paths[0])
            return
        menu = QMenu(self)
        for path in result.paths:
            action = menu.addAction(path.name.replace("&", "&&"))
            action.setData(path)
        action = menu.exec(self.open_button.mapToGlobal(self.open_button.rect().bottomLeft()))
        if action is not None:
            self._open_path(action.data())
        menu.deleteLater()

    def _open_path(self, path):
        if not path.exists() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            self.details.appendPlainText(f"\n无法打开 · {path}")
