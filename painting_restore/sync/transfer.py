"""Compare game manifests and publish only verified downloads."""
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import shutil
import sqlite3
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .mumu import META, REMOTE
from ..tasks import output_lock

CATEGORIES = {"painting", "paintingface", "live2d", "live2dmask", "spinepainting",
              "bg", "loadingbg", "newloading", "gallerypic", "mangapic", "storymap",
              "updatebg", "clutter", "squareicon", "shipyardicon", "dependencies",
              "custom_builtin", "herohrzicon"}
APK = "安装包/base.apk"


def package_path(text):
    if not text.strip().strip('"'):
        raise ValueError("请选择本机游戏包根目录")
    p = Path(text.strip().strip('"')).expanduser()
    if not p.is_absolute():
        raise ValueError("请使用绝对路径")
    if p.name.lower() == "assetbundles":
        p = p.parent
    if p.name.lower() == "files":
        p = p.parent
    return p.resolve()


def parse(metadata):
    entries = {}
    folded = set()
    for filename, payload in metadata.items():
        if not META.fullmatch(filename):
            raise ValueError("无效清单文件名")
        if not filename.endswith(".csv"):
            continue
        for row in payload.decode("utf-8-sig").splitlines():
            if not row.strip():
                continue
            name, size, digest = row.rsplit(",", 2)
            if (any(part in ("", ".", "..") or part.endswith((" ", ".")) or
                    PureWindowsPath(part).is_reserved() for part in name.split("/"))
                    or re.search(r'[<>:"\\|?*\x00-\x1f]', name)
                    or not re.fullmatch(r"[0-9]+", size)
                    or not re.fullmatch(r"[a-fA-F0-9]{32}", digest)
                    or name.casefold() in folded):
                raise ValueError(f"清单条目无效或重名：{name}")
            entries[name] = (int(size), digest.lower())
            folded.add(name.casefold())
    if not entries:
        raise ValueError("资源清单为空，请在游戏内完成下载")
    return entries


def digest(path, algorithm="md5"):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, algorithm).hexdigest()


def local_metadata(package):
    folder = package / "files"
    snapshot = package / ".painting-restore" / "snapshot.json"
    check_path(package, snapshot)
    if snapshot.is_file():
        return {k: v.encode("utf8") for k, v in json.loads(snapshot.read_text("utf8")).items()}
    if not folder.is_dir():
        return {}
    return {p.name: p.read_bytes() for p in folder.iterdir() if META.fullmatch(p.name) and p.is_file()}


def version(metadata):
    return metadata.get("version.txt", b"?").decode("utf-8-sig").strip()


def local_path(package, name):
    return package / (APK if name == APK else "files/AssetBundles/" + name)


def check_path(root, path):
    for part in (path, *path.parents):
        if part == root:
            return
        if part.is_symlink() or part.is_junction():
            raise ValueError(f"不允许通过链接写入：{part}")
    raise ValueError("路径超出目标目录")


def check_cancel(stopped):
    if stopped():
        raise RuntimeError("同步已取消，已校验的缓存可在下次同步复用")


def local_stamp(path):
    try:
        stat = path.stat()
    except FileNotFoundError:
        return None
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_ino


@dataclass
class Plan:
    package: Path
    metadata: dict
    old: dict
    changes: dict
    removed: list
    apk: tuple | None
    full: bool
    targets: dict

    @property
    def size(self):
        return sum(info[1] for info in self.changes.values())

    def summary(self):
        counts = Counter(v[0] for v in self.changes.values())
        return (f"版本 {version(self.old)} → {version(self.metadata)}  ·  新增 {counts['新增']}  "
                f"更新 {counts['更新']}  修复 {counts['修复']}  保留 {len(self.removed)}  "
                f"待同步 {self.size / 1048576:,.1f} MiB")


def plan(device, package, full=False, include_apk=False, verify=False,
         progress=lambda s: None, stopped=lambda: False):
    package = Path(package).resolve()
    if package == Path(package.anchor) or package.name.lower() in {"files", "assetbundles"}:
        raise ValueError("请指定游戏包根目录（files 的上一级），不能使用磁盘根目录")
    check_path(package, package / "files" / "AssetBundles")
    progress("读取游戏版本和资源清单…")
    metadata = device.metadata()
    entries = parse(metadata)
    old = local_metadata(package)
    previous = parse(old) if any(n.endswith(".csv") for n in old) else {}
    changes = {}
    targets = {}
    def selected(name):
        return full or name.split("/", 1)[0] in CATEGORIES
    parent = None
    for i, (name, (size, md5)) in enumerate(sorted(entries.items())):
        check_cancel(stopped)
        if not selected(name):
            continue
        if i % 250 == 0:
            progress(f"核对资源 {i + 1}/{len(entries)}")
        path = local_path(package, name)
        if path.parent != parent:
            parent = path.parent
            try:
                with os.scandir(parent) as contents:
                    sizes = {f.name.casefold(): f.stat().st_size for f in contents if f.is_file()}
            except FileNotFoundError:
                sizes = {}
        actual = sizes.get(path.name.casefold())
        if actual is None:
            reason = "修复" if name in previous else "新增"
        else:
            same = previous.get(name) == (size, md5)
            if actual == size and ((same and not verify) or digest(path) == md5):
                continue
            reason = "修复" if same else "更新"
        changes[name] = (reason, size, md5)
        targets[name] = None if actual is None else local_stamp(path)
    removed = sorted(n for n in previous.keys() - entries.keys() if selected(n))
    apk = None
    if include_apk:
        progress("校验模拟器与本地 APK，首次读取可能需要一些时间…")
        apk = device.apk()
        path = package / APK
        check_path(package, path)
        apk_stamp = local_stamp(path)
        if not path.is_file() or path.stat().st_size != apk[1] or digest(path, "sha256") != apk[2]:
            changes[APK] = ("更新" if path.exists() else "新增", *apk[1:])
            targets[APK] = apk_stamp
    return Plan(package, metadata, old, changes, removed, apk, full, targets)


def history(package):
    path = package / ".painting-restore" / "history.sqlite"
    if not path.is_file():
        return []
    from contextlib import closing
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT created, summary, changes FROM runs ORDER BY rowid DESC LIMIT 20").fetchall()


def record(plan, cache):
    from contextlib import closing
    with closing(sqlite3.connect(cache / "history.sqlite")) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS runs(created TEXT, summary TEXT, changes TEXT)")
        rows = {k: v[0] for k, v in plan.changes.items()}
        rows.update(dict.fromkeys(plan.removed, "保留"))
        db.execute("INSERT INTO runs VALUES(datetime('now','localtime'),?,?)",
                   (plan.summary(), json.dumps(rows, ensure_ascii=False)))
        db.execute("DELETE FROM runs WHERE rowid NOT IN (SELECT rowid FROM runs ORDER BY rowid DESC LIMIT 20)")


def apply(device, plan, progress=lambda s: None, stopped=lambda: False):
    package = plan.package
    cache = package / ".painting-restore"
    check_path(package, cache / "history.sqlite")
    with output_lock(package):
        if local_metadata(package) != plan.old:
            raise RuntimeError("本地清单已改变，请重新检测")
        cache.mkdir(parents=True, exist_ok=True)
        staged = {}
        needed = 0
        for name, (_, size, checksum) in plan.changes.items():
            check_cancel(stopped)
            target = local_path(package, name)
            check_path(package, target)
            temp = cache / hashlib.sha256((name + checksum).encode()).hexdigest()
            check_path(package, temp)
            algorithm = "sha256" if name == APK else "md5"
            valid = temp.is_file() and temp.stat().st_size == size and digest(temp, algorithm) == checksum
            if not valid:
                needed += size
            staged[name] = (target, temp, algorithm, valid)
        if shutil.disk_usage(cache).free < needed + sum(map(len, plan.metadata.values())):
            raise RuntimeError("磁盘剩余空间不足，未替换本地资源")
        done = sum(item[-1] for item in staged.values())
        progress(f"复用 {done}/{len(staged)} 个已校验文件")
        for batch in batches(staged, plan.changes, hasattr(device, "pull_many")):
            check_cancel(stopped)
            fetch(device, plan, cache, staged, batch, stopped)
            done += len(batch)
            progress(f"已校验 {done}/{len(staged)}  {batch[-1]}")
        progress("复核模拟器清单…")
        if device.metadata() != plan.metadata or (APK in staged and device.apk() != plan.apk):
            raise RuntimeError("游戏正在更新，已保留下载缓存，请稳定后重新检测")
        check_cancel(stopped)
        progress("检查本地文件是否在检测后发生变化…")
        for name, (target, _, _, _) in staged.items():
            check_cancel(stopped)
            check_path(package, target)
            if local_stamp(target) != plan.targets[name]:
                raise RuntimeError(f"本地文件已改变，请重新检测：{name}")
        check_cancel(stopped)
        progress("正在保存资源，最后更新清单…")
        for name, (target, temp, _, _) in staged.items():
            check_path(package, target)
            target.parent.mkdir(parents=True, exist_ok=True)
            if local_stamp(target) != plan.targets[name]:
                raise RuntimeError(f"本地文件已改变，请重新检测：{name}")
            os.replace(temp, target)
        # A partial sync must never mark unrelated resources as up to date.
        # Store one atomically replaced baseline, even when switching scopes.
        if plan.full:
            saved = plan.metadata
            for name, data in saved.items():
                target = package / "files" / name
                check_path(package, target)
                target.parent.mkdir(parents=True, exist_ok=True)
                if not target.is_file() or target.read_bytes() != data:
                    atomic_write(cache, target, data)
        else:
            entries = {k: v for k, v in parse(plan.metadata).items() if k.split("/", 1)[0] in CATEGORIES}
            if any(k.endswith(".csv") for k in plan.old):
                entries.update({k: v for k, v in parse(plan.old).items() if k.split("/", 1)[0] not in CATEGORIES})
            saved = {k: v for k, v in plan.metadata.items() if k.endswith(".txt")}
            if entries:
                saved["hashes.csv"] = "".join(f"{k},{size},{md5}\n" for k, (size, md5) in entries.items()).encode()
        encoded = json.dumps({k: v.decode("utf8") for k, v in saved.items()}, ensure_ascii=False)
        atomic_write(cache, cache / "snapshot.json", encoded.encode("utf8"))
        record(plan, cache)


def atomic_write(cache, target, data):
    with NamedTemporaryFile(dir=cache, delete=False) as stream:
        stream.write(data)
    os.replace(stream.name, target)

def batches(staged, changes, multiple):
    # adb pull flattens names in a multi-source transfer.
    names, leaves, size = [], set(), 0
    for name, (_, _, _, cached) in staged.items():
        if cached:
            continue
        leaf = Path(name).name.casefold()
        length = changes[name][1]
        if names and (not multiple or leaf in leaves or len(names) >= 32 or
                      size + length > 64 * 1024**2 or name == APK):
            yield names
            names, leaves, size = [], set(), 0
        names.append(name)
        leaves.add(leaf)
        size += length
    if names:
        yield names


def fetch(device, plan, cache, staged, batch, stopped):
    remaining = {name: plan.apk[0] if name == APK else REMOTE + "/AssetBundles/" + name
                 for name in batch}
    for attempt in range(3):
        check_cancel(stopped)
        with TemporaryDirectory(dir=cache) as tmp:
            try:
                if len(remaining) > 1:
                    device.pull_many(list(remaining.values()), tmp)
                else:
                    source = next(iter(remaining.values()))
                    device.pull(source, Path(tmp) / Path(source).name)
                for name, source in list(remaining.items()):
                    _, size, checksum = plan.changes[name]
                    _, temp, algorithm, _ = staged[name]
                    part = Path(tmp) / Path(source).name
                    if part.stat().st_size != size or digest(part, algorithm) != checksum:
                        raise ValueError(f"{name} 校验失败，可能尚未完成游戏下载")
                    os.replace(part, temp)
                    del remaining[name]
                return
            except (OSError, ValueError, RuntimeError) as error:
                if attempt == 2 or stopped():
                    raise RuntimeError(f"{next(iter(remaining))}：{error}") from error
