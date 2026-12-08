import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from painting_restore import cubism_motion, live2d_metadata


def pointer(path_id, file_id=0):
    return {"m_FileID": file_id, "m_PathID": path_id}


def unity_object(kind, name, tree=None):
    return SimpleNamespace(type=SimpleNamespace(name=kind), peek_name=lambda: name,
                           read_typetree=lambda: tree)


class Live2DMetadataTest(unittest.TestCase):
    def test_events_preserve_arguments_and_use_clip_relative_time(self):
        event = {"time": 1.5, "functionName": "OnAnimEvent", "data": "音声",
                 "intParameter": 7, "floatParameter": .25, "messageOptions": 1,
                 "objectReferenceParameter": pointer(-7476458951742491279, 2)}
        events = [event, {**event, "time": 5.0}]
        key = (1, cubism_motion.crc("Value"), 2)
        clip = {"m_SampleRate": 30, "m_Events": events,
                "m_MuscleClip": {"m_StartTime": 1, "m_StopTime": 3, "m_Clip": {
                    "m_StreamedClip": {"curveCount": 0, "data": []},
                    "m_DenseClip": {"m_CurveCount": 0, "m_FrameCount": 0, "m_SampleArray": []},
                    "m_ConstantClip": {"data": [.4]}}},
                "m_ClipBindingConstant": {"genericBindings": [
                    {"path": key[0], "attribute": key[1], "script": pointer(2), "typeID": 114}]}}
        bindings = cubism_motion.Bindings({key: ("Parameter", "Test")}, {}, {}, {}, {}, {}, set())

        motion, _ = cubism_motion.convert(None, bindings, clip)

        self.assertEqual(len(cubism_motion.animation_events(clip)), 2)
        self.assertEqual(motion["Meta"]["UserDataCount"], 1)
        event_data, = motion["UserData"]
        self.assertEqual(event_data["Time"], .5)
        self.assertEqual(json.loads(event_data["Value"]),
                         {**event, "objectReferenceParameter": pointer("-7476458951742491279", 2)})
        self.assertEqual(motion["Meta"]["TotalUserDataSize"], len(event_data["Value"].encode("utf8")))

    def test_only_source_default_idle_and_unambiguous_fades_are_automated(self):
        def state(name_id, clip_index):
            node = {"data": {"m_ClipID": clip_index, "m_ChildIndices": []}}
            return {"data": {"m_NameID": name_id, "m_Loop": True,
                             "m_BlendTreeConstantArray": [{"data": {"m_NodeArray": [node]}}]}}

        def transition(destination, duration, fixed=True):
            return {"data": {"m_DestinationState": destination, "m_TransitionDuration": duration,
                             "m_HasFixedDuration": fixed, "m_TransitionOffset": 0, "m_HasExitTime": False}}

        machine = {"m_DefaultState": 0, "m_StateConstantArray": [state(10, 0), state(11, 1), state(12, 2)],
                   "m_AnyStateTransitionConstantArray": [transition(0, .5), transition(1, .2),
                                                        transition(1, .3), transition(2, .4, False)]}
        controller = {"m_Name": "Controller", "m_TOS": [(10, "idle"), (11, "idle1"), (12, "other")],
                      "m_AnimationClips": [pointer(3), pointer(4), pointer(5)],
                      "m_Controller": {"m_LayerArray": [{"data": {"m_StateMachineIndex": 0}}],
                                       "m_StateMachineArray": [{"data": machine}]}}
        objects = {1: unity_object("Animator", "", {"m_GameObject": pointer(20), "m_Controller": pointer(2)}),
                   2: unity_object("AnimatorController", "", controller),
                   3: unity_object("AnimationClip", "idle"), 4: unity_object("AnimationClip", "idle1"),
                   5: unity_object("AnimationClip", "other")}

        animators, idle, fades = live2d_metadata.animator_metadata(objects, {20})

        self.assertEqual(idle, {3})
        self.assertEqual(fades, {3: {"FadeInTime": .5}})
        self.assertEqual(len(animators[0]["machines"][0]["transitions"]), 4)
        self.assertEqual(live2d_metadata.animator_metadata(objects, {21}), ([], set(), {}))

    def test_hit_area_and_display_name_require_their_native_component(self):
        scripts = ["CubismDrawable", "CubismRaycastable", "CubismParameter", "CubismDisplayInfoParameterName"]
        objects = {i: unity_object("MonoScript", name) for i, name in enumerate(scripts, 1)}
        objects[10] = unity_object("GameObject", "Game Hit Region")
        for i, (script, owner, fields) in enumerate([
            (1, 10, {"_unmanagedIndex": 0}), (2, 10, {"m_Enabled": 1}),
            (3, 11, {"_unmanagedIndex": 0}), (4, 11, {"Name": "名字"}),
            (4, 12, {"Name": "Unbound"}), (2, 12, {"m_Enabled": 1}),
        ], 20):
            tree = {"m_Script": pointer(script), "m_GameObject": pointer(owner), **fields}
            objects[i] = unity_object("MonoBehaviour", "", tree)

        with patch.object(live2d_metadata, "model_ids", return_value={"Parameter": ["P1"], "Drawable": ["Mesh1"]}):
            result = live2d_metadata.collect_model_metadata(objects)

        self.assertEqual(result["hit_areas"], [{"Id": "Mesh1", "Name": "Game Hit Region"}])
        self.assertEqual(result["display_info"]["Parameters"], [{"Id": "P1", "Name": "名字", "GroupId": ""}])
