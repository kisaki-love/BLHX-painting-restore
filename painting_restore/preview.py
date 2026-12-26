"""Static painting previews, without export side effects or Qt dependencies."""
from concurrent.futures import CancelledError
from dataclasses import dataclass
import gc
from pathlib import Path
from zlib import compress, decompress

from PIL import Image

from . import rendering
from .asset_scope import is_censored_variant, is_npc_painting
from .bundle_source import bundle_exists
from .tasks import safe_name


def _check(stopped):
    if stopped():
        raise CancelledError()


def _thumbnail(image):
    thumb = image.copy() if max(image.size) <= 72 else image.reduce(max(image.size) // 72)
    thumb.thumbnail((72, 72), Image.Resampling.LANCZOS)
    return thumb.convert("RGBA")


@dataclass
class _Strip:
    size: tuple[int, int]
    at: tuple[int, int]
    data: bytes

    def draw(self, canvas):
        with Image.frombytes("RGBA", self.size, decompress(self.data)) as image:
            canvas.alpha_composite(image, self.at)


def _strips(image, x, y, canvas_size, stopped):
    # Only store visible pixels. Limit the temporary decode buffers to ~4 MiB
    # each, rather than retaining multiple uncompressed 8k images.
    left, top, right, bottom = image.getbbox() or (0, 0, 0, 0)
    left, top = max(left, -x), max(top, -y)
    right, bottom = min(right, canvas_size[0] - x), min(bottom, canvas_size[1] - y)
    if left >= right or top >= bottom:
        return
    rows = max(1, 1024 * 1024 // (right - left))
    for row in range(top, bottom, rows):
        _check(stopped)
        with image.crop((left, row, right, min(row + rows, bottom))) as strip:
            if strip.getbbox():
                yield _Strip(strip.size, (x + left, y + row), compress(strip.tobytes(), level=1))


class Preview:
    """One selected painting. The first render can use the compositor's base directly."""

    def __init__(self, size):
        self.size = size
        self.layers = []
        self.faces = ["默认表情"]
        self.face_layer = None
        self.issues = []
        self._base = None
        self._parts = []
        self._thumbs = []
        self._expressions = [None]
        self._rect = None
        self._offset = (0, 0)

    def _add(self, name, image):
        existing = {s.casefold() for s in self.layers}
        label, suffix = name, 1
        while label.casefold() in existing:
            suffix += 1
            label = f"{name}_{suffix}"
        self.layers.append(label)
        self._thumbs.append(_thumbnail(image))

    def thumbnail(self, index):
        return self._thumbs[index].copy()

    def render(self, hidden=(), face=0, stopped=lambda: False):
        """Render at original canvas resolution; callers own the returned image."""
        _check(stopped)
        if not 0 <= face < len(self.faces):
            raise ValueError("表情编号超出范围")
        hidden = set(hidden)
        if not hidden and self._base is not None:
            canvas, self._base = self._base, None
        else:
            self._base = None
            canvas = Image.new("RGBA", self.size, (255, 255, 255, 0))
            for index, strips in enumerate(self._parts):
                if index not in hidden:
                    for strip in strips:
                        _check(stopped)
                        strip.draw(canvas)
        expression = self._expressions[face]
        if expression is not None and self.face_layer not in hidden:
            rendering.paste_face(canvas, self._rect, expression, self._offset)
        _check(stopped)
        return canvas

    def save(self, path, hidden=(), face=0):
        """Save an independent PNG without replacing existing files or recording a job."""
        target = Path(path)
        if target.suffix.lower() != ".png":
            raise ValueError("请使用 .png 文件名")
        with self.render(hidden, face) as image:
            if image.getbbox() is None:
                raise ValueError("当前画面完全透明，请显示至少一个有效图层")
            with target.open("xb") as stream:
                try:
                    image.save(stream, format="PNG")
                    stream.flush()
                except BaseException:
                    stream.close()
                    target.unlink(missing_ok=True)
                    raise
        return target


def load(root: Path, name: str, stopped=lambda: False):
    """Read the same prefab, layer transforms and expressions as tasks.process."""
    _check(stopped)
    safe_name(name)
    if is_censored_variant(name) or is_npc_painting(name):
        raise ValueError("不支持预览此资源")
    root = Path(root)
    try:
        return _load(root, name, stopped)
    finally:
        # UnityPy readers and their file handles may form reference cycles.
        gc.collect()


def _load(root, name, stopped):
    prefab = rendering.read_prefab(str(root / "painting" / name), name)
    if not prefab.layers:
        raise ValueError("配置中没有可还原的图层")
    preview = Preview(prefab.canvas)

    def placed(label, image, x, y):
        strips = list(_strips(image, x, y, preview.size, stopped))
        if strips:
            preview._add(label, image)
            preview._parts.append(strips)

    probe = {}
    base, missing = rendering.composite(prefab, probe=probe, stage=lambda _: _check(stopped),
                                        placed_layer=placed)
    _check(stopped)
    if base.getbbox() is None:
        raise ValueError("立绘完全透明，请检查图层资源或补放同版本原始 APK")
    preview._base = base
    preview.issues.extend("缺少图层：" + label for label in missing
                          if not rendering.UI_LIKE.match(label) and not rendering.NUM_LIKE.match(label))
    rect = prefab.face_rect
    if not rect:
        return preview

    directory = root / "paintingface"
    faces, sprites = rendering.load_face_pack(str(directory), name)
    _check(stopped)
    has_pack = not faces and bundle_exists(directory / name)
    if has_pack:
        preview.issues.append("表情包存在，但未能读取可用贴图")
    placeholder = (not faces and not has_pack
                   and rect == ((base.width - 100) / 2, (base.height - 100) / 2, 100, 100))
    default = None
    if prefab.face_sprite_pid or "0" in faces or (probe.get("hole") and not placeholder):
        default = rendering.pick_default_face(prefab, faces, sprites, str(directory), name)
        if default is None:
            preview.issues.append("缺少补全主图所需的默认脸")
    if faces and default is None:
        preview._offset = rendering.align_face(next(iter(faces.values())), base, rect)
    preview._rect = rect
    preview._expressions[0] = default
    for i, image in enumerate(rendering.expression_faces(faces.values(), default), 1):
        _check(stopped)
        preview.faces.append(f"表情 {i}")
        preview._expressions.append(image)
    if default is not None or faces:
        preview.face_layer = len(preview.layers)
        preview._add("表情", default if default is not None else preview._expressions[1])
    _check(stopped)
    return preview
