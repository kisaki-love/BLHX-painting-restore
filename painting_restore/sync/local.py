"""Local snapshots are independent of MuMu and of the export receipts."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile

from ..bundle_source import _apk_candidates, _package_location
from ..tasks import locate


@dataclass
class Comparison:
    path: Path
    previous: dict | None
    current: dict
    changes: dict

    def summary(self):
        total = len(self.current["files"])
        if self.previous is None:
            return f"首次检测到 {total:,} 个资源。请保存快照，下次即可比较变化。"
        counts = Counter(self.changes.values())
        return (f"对比 {self.previous['time']}  ·  当前 {total:,} 项  ·  "
                f"新增 {counts['新增']}  修改 {counts['修改']}  移除 {counts['移除']}")

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False, mode="w", encoding="utf8") as tmp:
            json.dump(self.current, tmp, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp.name, self.path)


def compare(folder, progress=lambda text: None, stopped=lambda: False):
    root = locate(folder)
    package, _ = _package_location(root)
    key = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()
    path = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PaintingRestore" / "snapshots" / (key + ".json")
    old = json.loads(path.read_text("utf8")) if path.exists() else None
    entries = {}

    def add(name, fingerprint):
        if stopped():
            raise RuntimeError("已取消，原快照未改变")
        entries.setdefault(name.casefold(), fingerprint)
        if len(entries) % 500 == 0:
            progress(f"正在扫描本地资源，已读取 {len(entries):,} 项")

    def walk(directory, prefix):
        with os.scandir(directory) as files:
            for item in files:
                if stopped():
                    raise RuntimeError("已取消，原快照未改变")
                if item.is_symlink() or item.is_junction():
                    continue
                name = prefix + item.name
                if item.is_dir():
                    walk(item.path, name + "/")
                elif item.is_file():
                    stat = item.stat()
                    add(name, ["file", stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns])

    if root.is_dir():
        walk(root, "")
    if package:
        for apk in _apk_candidates(package):
            progress(f"检查内置资源：{apk.name}")
            with ZipFile(apk) as archive:
                for item in archive.infolist():
                    name = item.filename
                    if name.casefold().startswith("assets/assetbundles/") and name.casefold().endswith(".ys"):
                        add(name[len("assets/assetbundles/"):-3], ["apk", item.file_size, item.CRC])
    if stopped() or not entries:
        raise RuntimeError("扫描已取消或资源目录为空，原快照未改变")
    changes = {}
    if old is not None:
        previous = old["files"]
        for name in sorted(previous.keys() | entries.keys()):
            if name not in entries:
                changes[name] = "移除"
            elif name not in previous:
                changes[name] = "新增"
            elif previous[name] != entries[name]:
                changes[name] = "修改"
    return Comparison(path, old, {"time": datetime.now().isoformat(" ", "seconds"), "files": entries}, changes)
