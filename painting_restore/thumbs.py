"""Read local game previews outside the GUI thread."""

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

from PIL import Image
from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPixmap

from . import rendering
from .asset_scope import is_censored_variant
from .bundle_source import bundle_exists
from .dynamic_assets import IMAGE_DIRS, background_images


ICON_SIZE = 44
_PREVIEW_DIRS = {"card": ("shipyardicon", "squareicon"), "icon": ("squareicon", "shipyardicon"), "portrait": ("shipyardicon", "squareicon")}
_BACKGROUND_DIRS = {directory for folders in IMAGE_DIRS.values() for directory in folders}
_VARIANT_SUFFIX = re.compile(r"_(?:asmr|n)$", re.I)
_QUEUED_LIMIT = 48
_CACHE_LIMIT = 256
_CACHE_BYTES = 24 * 1024 * 1024


def _valid_name(name):
    return bool(name and name not in (".", "..") and not any(c in name for c in "/\\:")
                and not is_censored_variant(name))


def _icon_asset(path, name):
    _, objects = rendering._load_ab(str(path))
    for kind in ("Sprite", "Texture2D"):
        assets = [obj for obj in objects.values() if obj.type.name == kind]
        for obj in assets:
            if len(assets) == 1 or (obj.peek_name() or "").casefold() == name.casefold():
                try:
                    return obj.read().image
                except Exception:
                    continue
    return None


def _qimage(source):
    with source, source.convert("RGBA") as rgba:
        # Keep the entire image and its aspect ratio, limiting large backgrounds in the preview cache.
        rgba.thumbnail((1024, 1024), getattr(Image, "Resampling", Image).LANCZOS)
        width, height = rgba.size
        return QImage(rgba.tobytes(), width, height, width * 4, QImage.Format.Format_RGBA8888).copy()


def _read_preview(root, name, mode):
    directory, delim, bundle = name.partition("__")
    if delim and directory in _BACKGROUND_DIRS:
        if mode == "portrait" and _valid_name(bundle):
            images = background_images(root, directory, bundle)
            if images:
                return _qimage(images[0].image), f"{directory}/{bundle}"
        return QImage(), ""

    names = [name]
    while True:
        base = _VARIANT_SUFFIX.sub("", names[-1])
        if base == names[-1] or not _valid_name(base):
            break
        names.append(base)
    for directory in _PREVIEW_DIRS[mode]:
        for candidate in names:
            relative = f"{directory}/{candidate}"
            path = root / relative
            if bundle_exists(path):
                try:
                    source = _icon_asset(path, candidate)
                    if source is not None:
                        return _qimage(source), relative
                except Exception:
                    continue
    return QImage(), ""


class Thumbnails(QObject):
    """Accept GUI-thread requests and deliver (QImage, source path) asynchronously."""

    _ready = Signal(object, object)
    _deliver = Signal(int, object, object)

    def __init__(self, parent):
        super().__init__(parent)
        self.size = QSize(ICON_SIZE, ICON_SIZE)
        empty = QPixmap(self.size)
        empty.fill(QColor("#e7ecf2"))
        self.blank = QIcon(empty)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="asset-preview")
        self._cache = OrderedDict()
        self._cache_size = 0
        self._waiting = OrderedDict()
        self._running = None
        self._running_callbacks = []
        self._generation = 0
        self._closed = False
        self._ready.connect(self._decoded, Qt.ConnectionType.QueuedConnection)
        self._deliver.connect(self._notify, Qt.ConnectionType.QueuedConnection)

    def request(self, root, name, mode, callback):
        if self._closed:
            return
        if mode not in _PREVIEW_DIRS:
            raise ValueError(f"未知的预览模式：{mode}")
        if not root or not _valid_name(name):
            self._deliver.emit(self._generation, callback, (QImage(), ""))
            return

        key = Path(root), name, mode
        if key in self._cache:
            self._cache.move_to_end(key)
            self._deliver.emit(self._generation, callback, self._cache[key])
            return
        if (key, self._generation) == self._running:
            callbacks = self._running_callbacks
        else:
            if key not in self._waiting and len(self._waiting) >= _QUEUED_LIMIT:
                discarded = next((item for item in self._waiting if item[2] != "portrait"), next(iter(self._waiting)))
                for entry in self._waiting.pop(discarded):
                    self._deliver.emit(self._generation, entry, (QImage(), ""))
            callbacks = self._waiting.setdefault(key, [])
            if mode == "portrait":
                self._waiting.move_to_end(key, last=False)
        if callback not in callbacks:
            callbacks.append(callback)
        self._start_next()

    def _start_next(self):
        if self._running is not None or not self._waiting:
            return
        key, self._running_callbacks = self._waiting.popitem(last=False)
        self._running = key, self._generation
        future = self._pool.submit(_read_preview, *key)
        future.add_done_callback(lambda done: self._post_result(key, done))

    def _post_result(self, key, future):
        if not self._closed:
            try:
                self._ready.emit(key, future)
            except RuntimeError:
                # The owning window may already have been destroyed.
                pass

    def _decoded(self, key, future):
        if self._closed:
            return
        _, generation = self._running
        callbacks = self._running_callbacks
        self._running, self._running_callbacks = None, []
        if generation != self._generation:
            self._start_next()
            return
        try:
            result = future.result()
        except Exception:
            result = QImage(), ""
        self._cache[key] = result
        self._cache_size += result[0].sizeInBytes()
        while len(self._cache) > _CACHE_LIMIT or self._cache_size > _CACHE_BYTES:
            _, removed = self._cache.popitem(last=False)
            self._cache_size -= removed[0].sizeInBytes()
        for callback in callbacks:
            self._deliver.emit(generation, callback, result)
        self._start_next()

    def _notify(self, generation, callback, result):
        if not self._closed and generation == self._generation:
            image, source = result
            callback(QImage(image), source)

    def reset(self):
        """Forget cached images and pending callbacks after rescanning the source."""
        self._generation += 1
        self._cache.clear()
        self._cache_size = 0
        self._waiting.clear()
        self._running_callbacks.clear()

    def close(self):
        if not self._closed:
            self._closed = True
            self.reset()
            self._pool.shutdown(wait=False, cancel_futures=True)
