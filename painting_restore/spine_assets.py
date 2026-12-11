"""Extract the Spine assets referenced by the selected Unity prefab."""

from collections import Counter, defaultdict
from functools import lru_cache
import json
import ntpath
from pathlib import Path, PureWindowsPath
import re

from . import rendering
from .asset_scope import is_censored_path, is_censored_variant
from .bundle_source import bundle_exists, bundle_stamp


_VERSION = re.compile(r"\d+\.\d+(?:\.\d+)?(?:-[0-9A-Za-z.-]+)?\Z")
_ATLAS_VARIANT = re.compile(r"[_-]hx\d*$")
_INVALID_FILENAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_IS_RESERVED = getattr(ntpath, "isreserved", lambda name: PureWindowsPath(name).is_reserved())
_TRANSFORM_FIELDS = {
    "m_LocalPosition": "position", "m_LocalRotation": "rotation", "m_LocalScale": "scale",
    "m_AnchoredPosition": "anchored_position", "m_AnchorMin": "anchor_min",
    "m_AnchorMax": "anchor_max", "m_SizeDelta": "size_delta", "m_Pivot": "pivot",
}


@lru_cache(maxsize=4)
def _game_dependencies(path, _stamp):
    # The backing file or archive stamp invalidates a replaced game's manifest.
    _, objects = rendering._load_ab(str(path))
    for obj in objects.values():
        if obj.type.name == "MonoBehaviour" and obj.peek_name() == "dependencies":
            row = obj.read_typetree()
            return {name: tuple(value.get("m_Dependencies", ()))
                    for name, value in zip(row.get("m_Keys", ()), row.get("m_Values", ()))
                    if name.startswith("spinepainting/")}
    return {}


def _key(obj):
    return obj.assets_file.name.casefold(), obj.path_id


class _BundleReferences:
    def __init__(self, root, name):
        if is_censored_variant(name):
            raise ValueError("该资源不在支持的导出范围内。")
        self.root = root
        self.primary = root / "spinepainting" / name
        self.objects = {}
        self.sources = {}
        self.loaded = set()
        self.unreadable = {}
        self.primary_objects = self.load(self.primary)
        self.companions = [self.primary.with_name(name + "_res")]
        if name.casefold().endswith("_asmr"):
            self.companions.append(self.primary.with_name(name[:-5] + "_res"))
        self.dependencies = None

    def load(self, path):
        self.loaded.add(path)
        env, _ = rendering._load_ab(str(path))
        group = tuple(env.objects)
        for obj in group:
            key = _key(obj)
            self.objects.setdefault(key, obj)
            self.sources.setdefault(key, path.relative_to(self.root).as_posix())
        return group

    def dependency_paths(self, owner):
        if self.dependencies is None:
            manifest = self.root / "dependencies"
            try:
                self.dependencies = _game_dependencies(manifest, bundle_stamp(manifest))
            except Exception:
                self.dependencies = {}
        for entry in self.dependencies.get(self.sources[_key(owner)], ()):
            segments = entry.split("/")
            if not is_censored_path(entry) and all(_safe_filename(segment) for segment in segments):
                yield self.root.joinpath(*segments)

    def resolve(self, owner, ref):
        file_id, path_id = ref["m_FileID"], ref["m_PathID"]
        if not file_id:
            key = owner.assets_file.name.casefold(), path_id
        else:
            if not 0 < file_id <= len(owner.assets_file.externals):
                raise ValueError(f"无效的 Spine 文件引用：{file_id} / {path_id}")
            external = owner.assets_file.externals[file_id - 1].path
            key = external.replace("\\", "/").rsplit("/", 1)[-1].casefold(), path_id

        if key not in self.objects and file_id and path_id:
            for candidates in (self.companions, self.dependency_paths(owner)):
                for path in candidates:
                    if path in self.loaded or not bundle_exists(path):
                        continue
                    try:
                        self.load(path)
                    except Exception as error:
                        # Another dependency may supply the CAB named by the reference.
                        self.unreadable[path] = str(error) or type(error).__name__
                        continue
                    if key in self.objects:
                        return self.objects[key]
        if key not in self.objects:
            message = f"缺少 Spine 引用：{key[0]} / {path_id}"
            if self.unreadable:
                details = "；".join(f"{path.relative_to(self.root).as_posix()}（{reason}）"
                                  for path, reason in self.unreadable.items())
                message += f"。无法读取依赖包：{details}"
            raise ValueError(message)
        return self.objects[key]


def _text(obj):
    if obj.type.name != "TextAsset":
        raise ValueError(f"Spine 文本引用指向 {obj.type.name}")
    script = obj.read().m_Script
    return script.encode("utf-8", errors="surrogateescape") if isinstance(script, str) else bytes(script)


def _binary_string(data, start):
    value = 0
    for shift in range(0, 35, 7):
        byte = data[start]
        start += 1
        value |= (byte & 127) << shift
        if byte < 128:
            end = start + max(value - 1, 0)
            if end <= len(data):
                return data[start:end], end
            break
    raise ValueError("Spine 骨骼头不完整")


def _skeleton_format(data):
    json_error = None
    if data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith(b"{"):
        try:
            value = json.loads(data)
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            # A binary skeleton hash can also start with a left brace.
            json_error = error
        else:
            metadata = value.get("skeleton", {}) if isinstance(value, dict) else {}
            version = metadata.get("spine") if isinstance(metadata, dict) else None
            if isinstance(version, str) and _VERSION.fullmatch(version):
                return "json", version
            raise ValueError("JSON 缺少有效的 Spine 版本")
    try:
        _, version_offset = _binary_string(data, 0)
    except (IndexError, ValueError):
        version_offset = 0
    # Spine 3.x writes a length-prefixed hash string; 4.x writes an eight-byte hash.
    for offset in (version_offset, 8):
        try:
            value, _ = _binary_string(data, offset)
            version = value.decode("ascii")
        except (IndexError, UnicodeError, ValueError):
            continue
        if _VERSION.fullmatch(version):
            return "binary", version
    if json_error is not None:
        raise json_error
    raise ValueError("无法识别 Spine 骨骼文件的格式")


def _safe_filename(value):
    return (value and value not in (".", "..") and value == value.strip(" .")
            and not _INVALID_FILENAME.search(value) and not _IS_RESERVED(value)
            and not is_censored_variant(value))


def _file_name(value, accepted, extension):
    for suffix in accepted:
        if value.casefold().endswith(suffix):
            if not _safe_filename(value):
                raise ValueError(f"Spine 文件名无法写入：{value}")
            return value
    if not _safe_filename(value + extension):
        raise ValueError(f"Spine 文件名无法写入：{value}")
    return value + extension


def _atlas_pages(data):
    name = None
    pages = []
    page_fields = False
    for line in data.decode("utf-8-sig").splitlines():
        line = line.strip()
        if not line:
            name = None
            continue
        if name is None:
            if any(not _safe_filename(part) for part in line.split("/")) or not line.casefold().endswith(".png"):
                raise ValueError(f"无法写入 Spine 图集页：{line}")
            name = line
            pages.append({"file": name})
            page_fields = True
        elif page_fields and ":" not in line:
            page_fields = False
        elif page_fields:
            field, _, value = line.partition(":")
            if field == "size":
                pages[-1]["size"] = tuple(int(v) for v in value.split(","))
            elif field == "pma" and value.strip().casefold() in ("true", "false"):
                pages[-1]["premultiplied_alpha"] = value.strip().casefold() == "true"
    if not pages:
        raise ValueError("Spine 图集没有可读取的贴图页")
    return pages


def _atlas_texture(references, atlas, material_pointer):
    material = references.resolve(atlas, material_pointer)
    props = material.read_typetree()["m_SavedProperties"]
    for slot, value in props["m_TexEnvs"]:
        if slot == "_MainTex" and value["m_Texture"]["m_PathID"]:
            straight = dict(props.get("m_Floats", ())).get("_StraightAlphaInput")
            return references.resolve(material, value["m_Texture"]), None if straight is None else straight == 0
    raise ValueError(f"Spine 材质缺少主贴图：{material.peek_name()}")


def _atlas_stem(name):
    return name.casefold().removesuffix(".txt").removesuffix(".atlas")


def _original_atlas(references, atlas, skeleton_file):
    linked = references.resolve(atlas, atlas.read_typetree()["atlasFile"])
    name = linked.peek_name()
    if not is_censored_variant(name):
        return atlas

    # Some prefabs link the original skeleton to the variant atlas. Its original
    # atlas wrapper and text must both identify the same skeleton in the same CAB.
    stem = Path(skeleton_file.casefold().removesuffix(".bytes")).stem
    if _ATLAS_VARIANT.sub("", _atlas_stem(name)) == stem:
        cab = _key(atlas)[0]
        siblings = [candidate for candidate in references.objects.values()
                    if candidate.type.name == "MonoBehaviour" and _key(candidate)[0] == cab
                    and (candidate.peek_name() or "").casefold() == f"{stem}_atlas"]
        if len(siblings) == 1:
            candidate = siblings[0]
            settings = candidate.read_typetree()
            if settings.get("atlasFile") and settings.get("materials"):
                text = references.resolve(candidate, settings["atlasFile"])
                if _atlas_stem(text.peek_name()) == stem:
                    return candidate
    raise ValueError(f"{skeleton_file}：找不到与 {name} 对应的原版图集")


def _atlas_assets(references, atlas):
    tree = atlas.read_typetree()
    text_asset = references.resolve(atlas, tree["atlasFile"])
    data = _text(text_asset)
    pages = _atlas_pages(data)
    material_textures = {}
    for pointer in tree["materials"]:
        texture, pma = _atlas_texture(references, atlas, pointer)
        if texture.type.name != "Texture2D":
            raise ValueError(f"{text_asset.peek_name()}：Spine 材质未引用 Texture2D")
        material_textures.setdefault(texture.peek_name(), (texture, pma))
    textures = []
    for page in pages:
        matched = material_textures.get(Path(page["file"]).stem)
        if matched is None:
            raise ValueError(f"{page['file']}：Spine 图集页缺少同名主贴图")
        texture, pma = matched
        page.setdefault("premultiplied_alpha", pma)
        textures.append(texture)
    return text_asset, data, pages, textures


class _ExportFiles:
    def __init__(self, folder, sources):
        self.folder = folder
        self.sources = sources
        self.files = {}
        self.dimensions = {}

    def write(self, name, obj, data=None, expected=None):
        folded = name.casefold()
        key = _key(obj)
        prior = self.files.get(folded)
        if folded in ("parts.json", "manifest.json") or (prior and prior[0] != key):
            raise ValueError(f"Spine 导出文件名冲突：{name}")
        if prior and prior[1]["file"] != name:
            raise ValueError(f"Spine 图集包含大小写冲突的文件名：{name}")
        if prior and data is not None:
            return None

        target = self.folder / name
        dimensions = self.dimensions.get(folded)
        if data is not None:
            target.write_bytes(data)
        elif not prior:
            with obj.read().image as image:
                dimensions = image.size
                if expected and expected != (0, 0) and expected != dimensions:
                    raise ValueError(f"{name}：图集标记 {expected}，贴图实际为 {dimensions}")
                target.parent.mkdir(parents=True, exist_ok=True)
                image.save(target, format="PNG")
                self.dimensions[folded] = dimensions
        elif expected and expected != (0, 0) and expected != dimensions:
            raise ValueError(f"{name}：图集标记 {expected}，贴图实际为 {dimensions}")
        self.files[folded] = (key, {"file": name, "type": obj.type.name,
                                  "path_id": str(obj.path_id), "source_bundle": self.sources[key]})
        return dimensions


def _local_game_object(obj, row):
    pointer = row.get("m_GameObject", {})
    if pointer.get("m_PathID") and not pointer.get("m_FileID"):
        return _key(obj)[0], pointer["m_PathID"]
    return None


def _script_class(references, obj, row):
    pointer = row.get("m_Script", {})
    if not pointer.get("m_PathID"):
        return None
    try:
        script = references.resolve(obj, pointer)
        if script.type.name == "MonoScript":
            return script.read_typetree().get("m_ClassName")
    except Exception:
        # Unavailable script metadata cannot establish the component's role.
        return None
    return None


def _prefab_parts(references):
    transforms, siblings, behaviors, game_objects, standalone = {}, {}, [], {}, []
    split_animations = defaultdict(list)
    for obj in references.primary_objects:
        kind = obj.type.name
        if kind not in ("GameObject", "MonoBehaviour", "RectTransform", "Transform"):
            continue
        if kind == "GameObject":
            game_objects[obj.path_id] = obj.peek_name()
            continue
        try:
            row = obj.read_typetree()
        except Exception:
            continue
        if kind == "MonoBehaviour":
            if row.get("skeletonDataAsset", {}).get("m_PathID"):
                behaviors.append((obj, row))
            elif row.get("skeletonJSON") and row.get("atlasAssets"):
                standalone.append((obj, None))
            elif "animationName" in row and row.get("m_Enabled", True):
                owner = _local_game_object(obj, row)
                if owner is not None and _script_class(references, obj, row) == "SkeletonAnimation":
                    split_animations[owner].append(row)
        else:
            transforms[obj.path_id] = row
            siblings.update((child["m_PathID"], index) for index, child in enumerate(row.get("m_Children", ())))
    by_game_object = {row["m_GameObject"]["m_PathID"]: transform_id
                      for transform_id, row in transforms.items()}
    renderers_by_owner = Counter(_local_game_object(obj, row) for obj, row in behaviors)
    parts = []
    for obj, row in behaviors:
        game_object_id = row["m_GameObject"]["m_PathID"]
        name = game_objects.get(game_object_id) or obj.peek_name() or str(obj.path_id)
        hierarchy = []
        transform_id = by_game_object.get(game_object_id)
        seen = set()
        while transform_id in transforms and transform_id not in seen:
            seen.add(transform_id)
            transform = transforms[transform_id]
            hierarchy.append({"name": game_objects.get(transform["m_GameObject"]["m_PathID"]),
                              "sibling_index": siblings.get(transform_id, 0),
                              **{label: transform[key] for key, label in _TRANSFORM_FIELDS.items()
                                 if key in transform}})
            transform_id = transform.get("m_Father", {}).get("m_PathID")
        hierarchy.reverse()
        playback = row
        starting_animation = row.get("startingAnimation", row.get("_animationName"))
        if "startingAnimation" not in row and "_animationName" not in row and row.get("m_Enabled", True):
            # Spine 4.3 separates rendering and animation into components on the same GameObject.
            owner = _local_game_object(obj, row)
            animations = split_animations.get(owner, ())
            if (len(animations) == 1 and renderers_by_owner[owner] == 1
                    and _script_class(references, obj, row) in {"SkeletonGraphic", "SkeletonRenderer"}):
                playback = animations[0]
                starting_animation = playback["animationName"]
        info = {"name": name, "transforms": hierarchy, "initial_skin": row.get("initialSkinName"),
                "starting_animation": starting_animation,
                "starting_loop": bool(playback.get("startingLoop", playback.get("loop", False))),
                "time_scale": playback.get("timeScale"), "flip_x": bool(row.get("initialFlipX")),
                "flip_y": bool(row.get("initialFlipY"))}
        parts.append((obj, row, info))
    if not parts:
        return [(obj, row, {"name": obj.peek_name() or str(obj.path_id), "transforms": []})
                for obj, row in standalone]
    return sorted(parts, key=lambda part: [node["sibling_index"] for node in part[2]["transforms"]])


def _export_part(references, files, obj, row, info):
    skeleton = references.resolve(obj, row["skeletonDataAsset"]) if row is not None else obj
    settings = skeleton.read_typetree()
    if not settings["skeletonJSON"]["m_PathID"]:
        raise ValueError("源包中的 Spine 骨骼引用为空，未提供可导出的骨骼文件")
    text_asset = references.resolve(skeleton, settings["skeletonJSON"])
    data = _text(text_asset)
    kind, version = _skeleton_format(data)
    accepted = (".json",) if kind == "json" else (".skel", ".skel.bytes")
    skeleton_file = _file_name(text_asset.peek_name(), accepted, accepted[0])
    atlases = []
    for pointer in settings["atlasAssets"]:
        atlas = references.resolve(skeleton, pointer)
        atlas = _original_atlas(references, atlas, skeleton_file)
        text, atlas_data, pages, textures = _atlas_assets(references, atlas)
        atlas_file = _file_name(text.peek_name(), (".atlas", ".atlas.txt"), ".atlas")
        for page, texture in zip(pages, textures):
            page["size"] = files.write(page["file"], texture, expected=page.get("size"))
        files.write(atlas_file, text, atlas_data)
        atlases.append({"file": atlas_file, "pages": pages})
    if not atlases:
        raise ValueError("Spine 骨骼没有引用图集")
    files.write(skeleton_file, text_asset, data)
    return dict(info, skeleton=skeleton_file, skeleton_format=kind, spine_version=version,
                skeleton_scale=settings.get("scale"), atlases=atlases)


def export_spine(job, name, stage, folder, notes):
    stage("解析 Spine 预制体引用")
    references = _BundleReferences(job.root, name)
    files = _ExportFiles(folder, references.sources)
    issues, parts = [], []
    selected = _prefab_parts(references)
    if not selected:
        issues.append("没有找到 Spine 骨骼引用或独立骨骼数据。")
    for obj, row, info in selected:
        stage("导出 Spine 骨骼和图集 · " + info["name"])
        try:
            part = _export_part(references, files, obj, row, info)
        except Exception as error:
            issues.append(f"{info['name']}：{error}")
        else:
            part["order"] = len(parts)
            parts.append(part)
    if parts:
        (folder / "parts.json").write_text(json.dumps({"version": 1, "parts": parts}, indent=2,
                                                      ensure_ascii=False), encoding="utf-8")
    manifest = {"kind": "spine", "files": [info for _, info in files.files.values()],
                "issues": issues, "notes": notes}
    if parts:
        manifest["parts"] = "parts.json"
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    return issues
