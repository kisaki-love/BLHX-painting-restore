from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import os
import unittest

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from painting_restore.desktop import Worker
from painting_restore.desktop_sync import LocalDialog, SyncDialog
from painting_restore.desktop_queue import ExportQueue
from painting_restore.tasks import Job, Result


class FluentDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            cls.app = QApplication.instance() or QApplication([])

    def test_sync_prefers_workbench_defaults(self):
        with TemporaryDirectory() as tmp:
            prefs = {"fullSync": False, "syncApk": False, "verify": True, "afterSync": False}
            store = QSettings(str(Path(tmp) / "test.ini"), QSettings.Format.IniFormat)
            with (patch("painting_restore.desktop_sync.preferences", return_value=prefs),
                  patch("painting_restore.desktop_sync.QSettings", return_value=store),
                  patch("painting_restore.desktop_sync.discover", return_value="")):
                d = SyncDialog(None, Worker, "")
                self.app.processEvents()
                self.assertFalse(d.full.isChecked())
                self.assertFalse(d.apk.isChecked())
                self.assertTrue(d.verify.isChecked())
                self.assertFalse(d.after_sync.isChecked())
                d.close()

    def test_change_filters_and_paging_do_not_mutate_plan(self):
        d = LocalDialog(None, Worker, "")
        d.rows = {f"painting/ship_{i}": "修改" for i in range(610)}
        d.rows["spinepainting/ship"] = "新增"
        d.render()
        self.assertTrue(d.next.isEnabled())
        d.next.click()
        self.assertEqual(d.page, 1)
        d.kind.setCurrentText("新增")
        self.assertEqual(d.page, 0)
        self.assertEqual(d.matches, ["spinepainting/ship"])
        d.search.setText("absent")
        self.assertFalse(d.matches)
        self.assertEqual(len(d.rows), 611)
        d.close()

    def test_source_diagnostic_is_visible_but_not_a_failed_job(self):
        q = ExportQueue()
        self.addCleanup(q.close)
        q.begin(Job(Path("source"), Path("output"), ("ship",), asset_kind="live2d"), "Live2D")
        q.finish([Result("ship", "已导出（有说明）", "提交文件", "涉及默认待机")])
        self.assertTrue(q.issue_button.isEnabled())
        q.issue_button.click()
        self.assertEqual(q.tree.currentItem().text(1), "已导出（有说明）")
        self.assertFalse(q.retry_button.isEnabled())

    def test_queue_cycles_through_problems_and_retries_one(self):
        q = ExportQueue()
        retries = []
        q.retryRequested.connect(retries.append)
        q.begin(Job(Path("source"), Path("output"), ("ok", "bad", "partial")), "立绘")
        q.finish([Result("ok", "成功", "提交"), Result("bad", "失败", "读取"),
                  Result("partial", "部分完成", "检查")])
        self.assertTrue(q.issue_button.isEnabled())
        q.issue_button.click()
        self.assertEqual(q.tree.currentItem().text(0), "bad")
        q.issue_button.click()
        self.assertEqual(q.tree.currentItem().text(0), "partial")
        q.retry_button.click()
        self.assertEqual(retries[0].names, ("partial",))
        q.close()
