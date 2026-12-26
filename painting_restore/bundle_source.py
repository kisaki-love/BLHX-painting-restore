"""Read loose bundles and matching built-in bundles in an adjacent game APK."""

from functools import lru_cache
from pathlib import Path
import warnings
from zipfile import BadZipFile, ZipFile
from .incremental import observe


def _package_location(path):
    path = Path(path).absolute()
    root = next((part for part in (path, *path.parents)
                 if part.name.casefold() == "assetbundles"), None)
    if root is None:
        return None, ()
    relative = path.relative_to(root).parts
    if ".." in relative:
        return None, ()
    package = root.parent
    if package.name.casefold() == "files":
        package = package.parent
    return package, tuple(part.casefold() for part in relative)


def _apk_candidates(package):
    folders = (package, package / "安装包")
    candidates = []
    for index, folder in enumerate(folders):
        try:
            candidates.extend((file.name.casefold() != "base.apk", index, file.name.casefold(), file)
                              for file in folder.iterdir()
                              if file.suffix.casefold() == ".apk" and file.is_file())
        except OSError:
            continue
    return tuple(item[-1] for item in sorted(candidates))


def _file_stamp(stat):
    return stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns, stat.st_ino


@lru_cache(maxsize=8)
def _apk_index(apk, stamp):
    """Keep a central-directory index, while opening file handles only for reads."""
    folders = {}
    try:
        with ZipFile(apk) as archive:
            for entry in archive.infolist():
                parts = entry.filename.split("/")
                if (entry.is_dir() or entry.flag_bits & 1 or len(parts) < 3
                        or [part.casefold() for part in parts[:2]] != ["assets", "assetbundles"]
                        or any(part in ("", ".", "..") or "\\" in part for part in parts[2:])):
                    continue
                leaf = parts[-1]
                if not leaf.casefold().endswith(".ys") or len(leaf) <= 3:
                    continue
                leaf = leaf[:-3]
                if leaf in (".", ".."):
                    continue
                directory = tuple(part.casefold() for part in parts[2:-1])
                folders.setdefault(directory, {}).setdefault(leaf.casefold(), (leaf, entry.filename))
    except (BadZipFile, OSError, UnicodeError):
        return {}
    return folders


def _archive_indexes(package):
    if package is not None:
        for apk in _apk_candidates(package):
            try:
                stamp = _file_stamp(apk.stat())
            except OSError:
                continue
            yield apk, stamp, _apk_index(apk, stamp)


def _archive_member(path):
    package, directory = _package_location(path.parent)
    for apk, stamp, index in _archive_indexes(package):
        match = index.get(directory, {}).get(path.name.casefold())
        if match is not None:
            return apk, stamp, match[1]
    return None


def bundle_names(directory):
    """List the immediate files in a logical bundle directory in sorted order."""
    path = Path(directory)
    names = {}
    try:
        for file in sorted(path.iterdir(), key=lambda file: file.name):
            if file.is_file():
                names.setdefault(file.name.casefold(), file.name)
    except OSError:
        pass
    package, relative = _package_location(path)
    for _, _, index in _archive_indexes(package):
        for folded, (leaf, _) in index.get(relative, {}).items():
            names.setdefault(folded, leaf)
    return tuple(sorted(names.values()))


def bundle_directory_exists(directory):
    """Whether a logical bundle directory exists on disk or contains APK bundles."""
    path = Path(directory)
    return path.is_dir() or bool(bundle_names(path))


def bundle_exists(logical_path):
    observe(logical_path)
    path = Path(logical_path)
    return path.is_file() or _archive_member(path) is not None


def bundle_stamp(logical_path):
    """Return a cache key for the current backing file or APK member."""
    path = Path(logical_path)
    if path.is_file():
        return ("file", *_file_stamp(path.stat()))
    entry = _archive_member(path)
    if entry is None:
        raise FileNotFoundError(str(path))
    return ("apk", *entry)


def _read_member(path):
    entry = _archive_member(path)
    if entry is None:
        raise FileNotFoundError(str(path))
    apk, _, member = entry
    with ZipFile(apk) as archive:
        return archive.read(member)


def bundle_input(logical_path):
    """Give UnityPy a disk path for loose files and bytes for APK members."""
    observe(logical_path)
    path = Path(logical_path)
    if path.is_file():
        return str(path)
    return _read_member(path)


@lru_cache(maxsize=4)
def _game_dependencies(path, _stamp):
    import UnityPy

    source = bundle_input(path)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="No valid Unity version found.*")
        environment = UnityPy.load(path.read_bytes() if isinstance(source, str) else source)
    for obj in environment.objects:
        if obj.type.name == "MonoBehaviour" and obj.peek_name() == "dependencies":
            row = obj.read_typetree()
            return {name: tuple(value.get("m_Dependencies", ()))
                    for name, value in zip(row.get("m_Keys", ()), row.get("m_Values", ()))}
    return {}


def game_dependencies(root):
    manifest = Path(root) / "dependencies"
    observe(manifest)
    try:
        return _game_dependencies(manifest, bundle_stamp(manifest))
    except Exception:
        # Extracted directories can omit the manifest. Callers can still use named bundles.
        return {}
