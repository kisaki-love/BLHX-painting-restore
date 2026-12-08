"""Recover playback and display metadata from local Unity Live2D objects."""
from collections import defaultdict
import math

from .cubism_motion import model_ids


NATIVE_COMPONENTS = {"CubismParameter": "Parameter", "CubismPart": "PartOpacity",
                     "CubismDrawable": "Drawable"}
DISPLAY_COMPONENTS = {"CubismDisplayInfoParameterName": "Parameter",
                      "CubismDisplayInfoPartName": "PartOpacity"}


def local_id(pointer):
    if pointer and pointer.get("m_FileID") == 0:
        return pointer.get("m_PathID") or None
    return None


def components(objects, wanted):
    scripts = {pid: obj.peek_name() for pid, obj in objects.items() if obj.type.name == "MonoScript"}
    for pid, obj in objects.items():
        if obj.type.name != "MonoBehaviour":
            continue
        row = obj.read_typetree()
        cls = scripts.get(local_id(row.get("m_Script")))
        if cls in wanted:
            yield pid, cls, row


def mask_metadata(objects):
    """Extract the Unity render-texture configuration, independently of PNG atlases."""
    return [{"path_id": str(pid), "name": row["m_Name"],
             "size": row["_size"], "subdivisions": row["_subdivisions"],
             "render_texture_count": row["_renderTextureCount"]}
            for pid, _, row in components(objects, {"CubismMaskTexture"})
            if {"m_Name", "_size", "_subdivisions", "_renderTextureCount"} <= row.keys()]


def direct_state_clip(state, clip_ids):
    """Resolve a single-motion state and leave blends undesignated."""
    trees = state.get("m_BlendTreeConstantArray", [])
    nodes = trees[0]["data"]["m_NodeArray"] if len(trees) == 1 else []
    if len(nodes) == 1:
        node = nodes[0]["data"]
        index = node.get("m_ClipID", -1)
        if not node.get("m_ChildIndices") and 0 <= index < len(clip_ids):
            return clip_ids[index]
    return None


def transition_fade(transition):
    duration = transition.get("m_TransitionDuration")
    if (duration is not None and math.isfinite(duration) and duration >= 0
            and (duration == 0 or transition.get("m_HasFixedDuration"))
            and transition.get("m_TransitionOffset") == 0 and not transition.get("m_HasExitTime")):
        return duration
    return None


def animator_metadata(objects, model_owners):
    linked = set()
    for obj in objects.values():
        if obj.type.name == "Animator":
            row = obj.read_typetree()
            if row.get("m_Enabled", True) and local_id(row.get("m_GameObject")) in model_owners:
                linked.add(local_id(row.get("m_Controller")))

    animators, idle_clips = [], set()
    fade_candidates = defaultdict(set)
    for pid, obj in objects.items():
        if pid not in linked or obj.type.name != "AnimatorController":
            continue
        row = obj.read_typetree()
        names = dict(row.get("m_TOS", []))
        clip_ids = [local_id(pointer) for pointer in row.get("m_AnimationClips", [])]
        controller = row.get("m_Controller", {})
        layers = controller.get("m_LayerArray", [])
        base_machine = layers[0]["data"].get("m_StateMachineIndex") if layers else None
        machines = []
        for machine_index, entry in enumerate(controller.get("m_StateMachineArray", [])):
            machine = entry["data"]
            states = [state["data"] for state in machine["m_StateConstantArray"]]
            state_clips, state_records = {}, []
            default = machine.get("m_DefaultState")
            for i, state in enumerate(states):
                name = names.get(state.get("m_NameID"), "")
                record = {"name": name, "path": names.get(state.get("m_FullPathID"), ""),
                          "loop": state.get("m_Loop", False)}
                clip_id = direct_state_clip(state, clip_ids)
                clip = objects.get(clip_id)
                if clip is not None and clip.type.name == "AnimationClip":
                    state_clips[i] = clip_id
                    label = clip.peek_name()
                    record.update(clip=label, clip_path_id=str(clip_id))
                    if (machine_index == base_machine and i == default and name.casefold() == "idle"
                            and label and label.casefold() == "idle" and record["loop"]):
                        idle_clips.add(clip_id)
                state_records.append(record)

            transitions = []
            incoming = [(None, machine.get("m_AnyStateTransitionConstantArray", []))]
            incoming.extend((i, state.get("m_TransitionConstantArray", []))
                            for i, state in enumerate(states))
            for source, entries in incoming:
                for item in entries:
                    transition = item["data"]
                    destination = transition.get("m_DestinationState")
                    clip_id = state_clips.get(destination)
                    record = {"source_state": source, "destination_state": destination,
                              "unity": transition}
                    if clip_id is not None:
                        record["clip_path_id"] = str(clip_id)
                        if source is None:
                            fade_candidates[clip_id].add(transition_fade(transition))
                    transitions.append(record)
            machines.append({"default_state": default, "states": state_records, "transitions": transitions})
        animators.append({"name": row.get("m_Name"), "path_id": str(pid), "machines": machines})

    fades = {clip_id: {"FadeInTime": next(iter(values))} for clip_id, values in fade_candidates.items()
             if len(values) == 1 and None not in values}
    return animators, idle_clips, fades


def collect_model_metadata(objects):
    native = model_ids(objects, include_drawables=True)
    owners = defaultdict(lambda: defaultdict(set))
    display_names = defaultdict(lambda: defaultdict(set))
    model_owners, raycast_owners = set(), set()
    mask_references = []
    kinds = NATIVE_COMPONENTS.keys() | DISPLAY_COMPONENTS.keys() | {
        "CubismModel", "CubismRaycastable", "CubismMaskController"}
    for _, cls, row in components(objects, kinds):
        owner = local_id(row.get("m_GameObject"))
        if owner is None:
            continue
        if cls in NATIVE_COMPONENTS:
            kind = NATIVE_COMPONENTS[cls]
            index = row.get("_unmanagedIndex", -1)
            if 0 <= index < len(native.get(kind, [])):
                owners[kind][owner].add(native[kind][index])
        elif cls in DISPLAY_COMPONENTS and row.get("Name"):
            display_names[DISPLAY_COMPONENTS[cls]][owner].add(row["Name"])
        elif cls == "CubismModel":
            model_owners.add(owner)
        elif cls == "CubismRaycastable" and row.get("m_Enabled"):
            raycast_owners.add(owner)
        elif cls == "CubismMaskController":
            pointer = row.get("_maskTexture", {})
            if pointer.get("m_PathID"):
                mask_references.append({"file_id": pointer["m_FileID"], "path_id": str(pointer["m_PathID"])})

    areas = defaultdict(set)
    for owner in raycast_owners:
        drawable = owners["Drawable"].get(owner, set())
        game_object = objects.get(owner)
        if len(drawable) == 1 and game_object is not None and game_object.type.name == "GameObject":
            name = game_object.peek_name()
            if name:
                areas[name].update(drawable)
    hit_areas = [{"Id": next(iter(ids)), "Name": name} for name, ids in sorted(areas.items()) if len(ids) == 1]

    display_info = {"Version": 3, "Parameters": [], "ParameterGroups": [], "Parts": []}
    for kind, target in (("Parameter", "Parameters"), ("PartOpacity", "Parts")):
        by_id = defaultdict(set)
        for owner, names in display_names[kind].items():
            ids = owners[kind].get(owner, set())
            if len(ids) == 1:
                by_id[next(iter(ids))].update(names)
        for native_id in native.get(kind, []):
            if len(by_id[native_id]) == 1:
                record = {"Id": native_id, "Name": next(iter(by_id[native_id]))}
                if kind == "Parameter":
                    record["GroupId"] = ""
                display_info[target].append(record)

    animators, idle_clips, fades = animator_metadata(objects, model_owners)
    return {"display_info": display_info if display_info["Parameters"] or display_info["Parts"] else None,
            "hit_areas": hit_areas, "animators": animators, "idle_clips": idle_clips,
            "motion_fades": fades, "mask_references": mask_references}
