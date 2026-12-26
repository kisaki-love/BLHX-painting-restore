"""Local export receipts. A sync never marks an export as complete."""
from contextlib import contextmanager, closing
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from . import __version__

_active = ContextVar("painting_inputs", default=None)


def stamp(path):
    from .bundle_source import bundle_stamp
    try:
        return json.dumps(bundle_stamp(path), default=str)
    except FileNotFoundError:
        return None


def observe(path):
    deps = _active.get()
    if deps is not None:
        name = str(Path(path).absolute())
        if name not in deps:
            deps[name] = stamp(path)


@contextmanager
def tracking():
    deps = {}
    token = _active.set(deps)
    try:
        yield deps
    finally:
        _active.reset(token)


def file_key(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns, stat.st_ino]


class Receipts:
    def __init__(self, job):
        directory = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PaintingRestore"
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "exports.sqlite"
        self.scope = json.dumps([os.path.normcase(str(p.resolve())) for p in (job.root, job.output)]
                                + [job.asset_kind])
        self.options = json.dumps([__version__] + ([job.layers, job.expressions, job.align]
                                                    if job.asset_kind == "painting" else []))
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS exports(scope TEXT, name TEXT, payload TEXT, "
                       "PRIMARY KEY(scope, name))")
            self.rows = dict(db.execute("SELECT name,payload FROM exports WHERE scope=?", (self.scope,)))

    def state(self, name):
        if name not in self.rows:
            return "未导出"
        if not self.rows[name]:
            return "待重试"
        options, inputs, outputs = json.loads(self.rows[name])
        try:
            if not outputs or any(file_key(Path(p)) != value for p, value in outputs.items()):
                return "成品缺失或改动"
            if options != self.options or not inputs or any(stamp(p) != value for p, value in inputs.items()):
                return "资源或选项变化"
        except OSError:
            return "待重试"
        return "已是最新"

    def record(self, name, inputs=None, outputs=()):
        payload = ""
        if inputs:
            files = {}
            for target in outputs:
                for p in target.rglob("*") if target.is_dir() else [target]:
                    if p.is_file():
                        files[str(p)] = file_key(p)
            payload = json.dumps([self.options, inputs, files])
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO exports VALUES(?,?,?)", (self.scope, name, payload))
        self.rows[name] = payload
