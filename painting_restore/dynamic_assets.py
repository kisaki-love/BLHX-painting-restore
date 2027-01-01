"""Export source assets; Unity AnimationClips are preserved as serialized objects."""
import json
from pathlib import Path
import re

from . import cubism_motion, live2d_metadata, rendering
from .asset_scope import is_censored_path, is_censored_variant, is_npc_painting
from .bundle_source import bundle_exists, bundle_names

SOURCES = {"spine": "spinepainting", "live2d": "live2d", "background": "background", "startup": "startup"}
IMAGE_DIRS = {"background": ("bg", "loadingbg", "newloading", "gallerypic", "mangapic", "storymap"),
              "startup": ("loadingbg", "updatebg", "clutter")}
LOGIN_IMAGES = frozenset({"assigned_bg_login_year", "logo"})
_REGION_PATH = re.compile(r"^assets/rescategories/([^/]+)/")


def background_location(asset):
    path = asset.replace("\\", "/").casefold()
    region = _REGION_PATH.match(path)
    return (region[1], "assets/" + path[region.end():]) if region else ("", path)


def image_entry(kind, directory, bundle):
    """Classify known background bundles, including distinct full gallery images."""
    if (directory not in IMAGE_DIRS[kind] or not bundle or bundle.startswith(".")
            or any(separator in bundle for separator in "/\\:")
            or is_censored_variant(bundle)):
        return False
    name = bundle.casefold()
    if name.endswith((".manifest", "_res")):
        return False
    if directory == "newloading" and name == "loading_data":
        return False  # 加载图路径索引，不包含可导出的纹理。
    if directory == "loadingbg":
        return name.startswith("login") == (kind == "startup")
    if directory in ("gallerypic", "mangapic"):
        return not name.endswith("_t")
    if directory == "clutter":
        return name in LOGIN_IMAGES
    return True


def image_catalog(root, kind):
    return tuple(sorted(f"{directory}__{name}" for directory in IMAGE_DIRS[kind]
                        for name in bundle_names(root / directory) if image_entry(kind, directory, name)))


def background_images(root, directory, bundle):
    """Read eligible textures or the unpacked background Sprite of a story map."""
    env, objects = rendering._load_ab(str(root / directory / bundle))
    sprite_atlas = directory == "storymap"
    asset_type = "Sprite" if sprite_atlas else "Texture2D"
    paths = {}
    for asset, pointer in env.container.items():
        if pointer.type.name == asset_type:
            paths.setdefault(pointer.path_id, []).append(asset)
    images = []
    for obj in objects.values():
        if obj.type.name != asset_type:
            continue
        aliases = paths.get(obj.path_id, [""])
        available = [asset for asset in aliases if not is_censored_path(asset)]
        if not available:
            continue
        locations = [background_location(asset) for asset in available]
        region, path = next((entry for entry in locations if entry[0] == "fanhx"), locations[0])
        image = obj.read()
        label = image.m_Name.casefold()
        if is_censored_variant(label):
            continue
        area = (round(image.m_Rect.width) * round(image.m_Rect.height) if sprite_atlas
                else image.m_Width * image.m_Height)
        # Dynamic loading prefabs have a dedicated background and separate character/UI layers.
        rank = (region in {"", "fanhx"}, label == f"tex_{bundle}_bg".casefold() or label == bundle.casefold(),
                label.endswith("_bg"), area, -obj.path_id)
        images.append((rank, image, region, path))
    originals = {path for _, _, region, path in images if region == "fanhx"}
    images = [(rank, image) for rank, image, region, path in images if region or path not in originals]
    if sprite_atlas and images:
        # The story-map atlas also packs route markers and UI. The full-size
        # background is its largest Sprite, independent of the atlas page size.
        largest = max(rank[3] for rank, _ in images)
        images = [(rank, image) for rank, image in images if rank[3] == largest]
    return [image for _, image in sorted(images, key=lambda entry: entry[0], reverse=True)]


def export_background(job, name, stage, folder):
    directory, _, bundle = name.partition("__")
    if not image_entry(job.asset_kind, directory, bundle):
        raise ValueError(f"无法识别背景资源：{name}")
    stage("读取背景图包")
    images = background_images(job.root, directory, bundle)
    if not images:
        raise ValueError("没有可导出的背景贴图。")
    stem = name.replace("~", "~~")
    for index, asset in enumerate(images, 1):
        stage(f"保存 PNG {index}/{len(images)} · {asset.m_Name}")
        suffix = "" if index == 1 else f"~{index}"
        with asset.image as image:
            image.save(folder / f"{stem}{suffix}.png", format="PNG")
    return []


def catalog(root, kind):
    if kind in IMAGE_DIRS:
        return image_catalog(root, kind)
    return tuple(sorted(name for name in bundle_names(root / SOURCES[kind])
                        if not name.casefold().endswith(("_res", ".manifest"))
                        and not is_censored_variant(name) and not is_npc_painting(name)))


def asset_filename(name):
    clean = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")[:110]
    if not clean or Path(clean).is_reserved():
        return "_" + clean
    return clean


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=True), encoding="utf8")


def binding_summary(files, motions):
    """Summarize source diagnostics separately from conversion errors."""
    affected = set()
    missing = set()
    count = empty = 0
    for item in files:
        for label, rows in item.get("binding_diagnostics", {}).items():
            if label == "empty":
                empty += 1
            elif label.startswith(("源模型无目标 ", "预制体路径不存在 ")):
                count += len(rows)
                if label.startswith("源模型无目标 "):
                    missing.add(label.split(" ", 1)[1])
            else:
                continue
            affected.add(item["file"])
    if not affected:
        return {}
    idle = {entry["File"] for entry in motions.get("Idle", [])}
    idle_files = sorted({item["file"] for item in files if item.get("source_clip") in affected
                         and item["file"] in idle})
    return dict(clips=len(affected), unmatched_bindings=count, missing_ids=sorted(missing),
                idle_clips=idle_files, empty_clips=empty)


def export_assets(job, name, stage, folder, notes=None):
    if notes is None:
        notes = []
    kind = job.asset_kind
    if is_censored_variant(name):
        raise ValueError("该资源不在支持的导出范围内。")
    if kind in IMAGE_DIRS:
        return export_background(job, name, stage, folder)
    if is_npc_painting(name):
        raise ValueError("NPC 立绘不在导出范围内。")
    if kind == "spine":
        from .spine_assets import export_spine
        return export_spine(job, name, stage, folder, notes)

    directory = job.root / SOURCES[kind]
    bundles = [directory / name]
    for extra in (directory / (name + "_res"), job.root / "live2dmask" / name):
        if bundle_exists(extra):
            bundles.append(extra)
    files, problems = [], []
    source_notes = []
    textures, mocs, physics, poses, expressions = {}, [], [], [], []
    motions = {}
    idle_motions = []
    effect_groups = {}
    display_info = None
    hit_areas = []
    metadata = {"animators": [], "masks": [], "mask_references": []}
    for bundle in bundles:
        stage("读取资源包 · " + bundle.name)
        objects = rendering._load_ab(str(bundle))[1]
        mask = bundle.parent.name == "live2dmask"
        bindings = None
        source_bundle = bundle.relative_to(job.root).as_posix()
        model_metadata = {}
        try:
            if mask:
                metadata["masks"].extend(dict(record, source_bundle=source_bundle)
                                         for record in live2d_metadata.mask_metadata(objects))
            else:
                model_metadata = live2d_metadata.collect_model_metadata(objects)
                display_info = display_info or model_metadata.get("display_info")
                hit_areas.extend(model_metadata.get("hit_areas", []))
                for key in ("animators", "mask_references"):
                    metadata[key].extend(dict(record, source_bundle=source_bundle)
                                         for record in model_metadata.get(key, []))
        except Exception as exc:
            notes.append(f"{bundle.name}：无法读取部分播放配置：{exc}")
        for obj in objects.values():
            typ = obj.type.name
            if typ not in ("TextAsset", "Texture2D", "AnimationClip", "MonoBehaviour"):
                continue
            if typ == "MonoBehaviour" and b"MOC3" not in obj.get_raw_data()[:2048]:
                continue
            stage("提取 " + typ)
            try:
                label = asset_filename(obj.peek_name() or str(obj.path_id))
                if is_censored_variant(label):
                    continue
                if typ == "AnimationClip":
                    relative = Path("AnimationClip") / (label + ".animclip.bin")
                    payload = obj.get_raw_data()
                elif typ == "MonoBehaviour":
                    payload = bytes(obj.read_typetree()["_bytes"])
                    if not payload.startswith(b"MOC3"):
                        continue
                    relative = Path(label + ".moc3")
                elif typ == "Texture2D":
                    relative = Path("mask" if mask else "textures") / (label + ".png")
                else:
                    value = obj.read().m_Script
                    payload = value.encode("utf8","surrogateescape") if isinstance(value,str) else bytes(value)
                    if label.lower().endswith((".physics3",".pose3",".exp3",".model3",".motion3")):
                        label += ".json"
                    relative = Path(label)
                    if label.casefold().endswith(".model3.json") or label.casefold()=="manifest.json":
                        relative = Path("source") / relative
                target = folder / relative
                if target.exists():
                    relative = relative.with_name(f"{obj.path_id}_{relative.name}")
                    target = folder / relative
                target.parent.mkdir(parents=True,exist_ok=True)
                if typ == "Texture2D":
                    obj.read().image.save(target,format="PNG")
                else:
                    target.write_bytes(payload)
                ref = relative.as_posix()
                files.append(dict(file=ref, type=typ, path_id=str(obj.path_id),
                                  source_bundle=source_bundle))
                if typ == "AnimationClip" and not mask:
                    try:
                        clip = obj.read_typetree()
                        events = cubism_motion.animation_events(clip)
                        if events:
                            files[-1]["animation_events"] = events
                        if bindings is None:
                            bindings = cubism_motion.binding_table(objects)
                        motion, skipped = cubism_motion.convert(obj, bindings, clip)
                        if skipped:
                            files[-1]["binding_diagnostics"] = skipped
                            absent = []
                            for component, details in skipped.items():
                                if component == "empty":
                                    source_notes.append(f"{label}：源动作没有绑定，已保留原始文件")
                                elif component.startswith("源模型无目标 "):
                                    absent.append(component.split(" ", 1)[1])
                                elif component.startswith("预制体路径不存在 "):
                                    source_notes.append(f"{label}：{len(details)} 条绑定的路径不在源预制体中，模型目标已完整核对")
                                elif component.startswith("控制器无目标 "):
                                    notes.append(f"{label}：控制器没有绑定参数，已保留原始轨道")
                                else:
                                    problems.append(f"{label}：{component} 有 {len(details)} 条绑定未转换")
                            if absent:
                                source_notes.append(f"{label}：当前预制体和模型均无对应的 {len(absent)} 个编号目标，详见清单")
                        if motion is None:
                            continue
                        for curve in motion["Curves"]:
                            if curve["Target"] == "Model" and curve["Id"] in bindings.groups:
                                effect_groups[curve["Id"]] = bindings.groups[curve["Id"]]
                        filename = relative.name.removesuffix(".animclip.bin") + ".motion3.json"
                        motion_path = Path("motions") / filename
                        (folder / "motions").mkdir(exist_ok=True)
                        fade = model_metadata.get("motion_fades", {}).get(obj.path_id, {})
                        motion["Meta"].update(fade)
                        (folder / motion_path).write_text(json.dumps(motion,allow_nan=False,separators=(",",":")),encoding="utf8")
                        motion_ref = {"File":motion_path.as_posix(), **fade}
                        motions.setdefault(label,[]).append(motion_ref)
                        if obj.path_id in model_metadata.get("idle_clips", ()):
                            idle_motions.append(motion_ref)
                        files.append(dict(file=motion_path.as_posix(),type="CubismMotion",source_clip=ref))
                    except Exception as exc:
                        problems.append(f"{label}：已保留原始动作，转换失败：{exc}")
                if mask:
                    continue
                if typ == "MonoBehaviour":
                    mocs.append(ref)
                elif typ == "Texture2D":
                    match = re.fullmatch(r"texture[_-]?(\d+)",label,re.I)
                    if match:
                        index=int(match[1])
                        if index in textures:
                            problems.append("重复的 Live2D 贴图索引：" + label)
                        textures[index]=ref
                elif typ == "TextAsset":
                    low=label.lower()
                    if low.endswith(".physics3.json"): physics.append(ref)
                    if low.endswith(".pose3.json"): poses.append(ref)
                    if low.endswith(".exp3.json"): expressions.append({"Name":label[:-10],"File":ref})
            except Exception as exc:
                problems.append(f"{typ} ({obj.path_id})：{exc}")
    stage("生成模型入口")
    if len(mocs)==1 and textures and sorted(textures)==list(range(len(textures))):
        refs={"Moc":mocs[0],"Textures":[textures[i] for i in range(len(textures))]}
        if len(physics)==1: refs["Physics"]=physics[0]
        if len(poses)==1: refs["Pose"]=poses[0]
        if expressions: refs["Expressions"]=expressions
        if idle_motions and "Idle" not in motions:
            motions["Idle"] = idle_motions
        if motions: refs["Motions"]=motions
        if display_info:
            cdi = name + ".cdi3.json"
            write_json(folder / cdi, display_info)
            refs["DisplayInfo"] = cdi
            files.append(dict(file=cdi, type="CubismDisplayInfo"))
        model = {"Version":3,"FileReferences":refs}
        if hit_areas:
            model["HitAreas"] = hit_areas
        if effect_groups:
            model["Groups"] = [dict(Target="Parameter", Name=effect, Ids=ids)
                               for effect, ids in sorted(effect_groups.items())]
        write_json(folder/(name+".model3.json"),model)
    else:
        problems.append("模型或贴图索引不完整，无法生成可靠的 model3.json。")
    summary = binding_summary(files, motions)
    if summary:
        message = [f"{summary['clips']} 个源动作有绑定说明"]
        if summary["unmatched_bindings"]:
            message.append(f"{summary['unmatched_bindings']} 条绑定在当前模型或预制体中没有匹配目标")
        if summary["idle_clips"]:
            message.append("涉及默认待机")
        if summary["empty_clips"]:
            message.append(f"{summary['empty_clips']} 个空动作")
        notes.append("，".join(message) + "。原始动作已保留，详见 manifest.json。")
    manifest = dict(kind=kind, files=files, issues=problems, notes=notes + source_notes)
    if summary:
        manifest["binding_summary"] = summary
    if any(metadata.values()):
        manifest["playback"] = {key: records for key, records in metadata.items() if records}
    write_json(folder/"manifest.json",manifest)
    return problems
