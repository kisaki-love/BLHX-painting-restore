import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image

from painting_restore.spine_assets import _skeleton_format, export_spine


def pointer(path_id, file_id=0):
    return {"m_FileID": file_id, "m_PathID": path_id}


class Object:
    def __init__(self, cab, path_id, kind, name="", tree=None, value=None):
        self.assets_file = cab
        self.path_id = path_id
        self.type = SimpleNamespace(name=kind)
        self.name = name
        self.tree = tree
        self.value = value

    def peek_name(self):
        return self.name

    def read_typetree(self):
        return self.tree

    def read(self):
        if self.type.name == "Texture2D":
            return SimpleNamespace(image=Image.new("RGBA", self.value))
        return SimpleNamespace(m_Script=self.value)


def atlas_material(texture_id, straight):
    return {"m_SavedProperties": {"m_TexEnvs": [("_MainTex", {"m_Texture": pointer(texture_id)})],
                                  "m_Floats": [("_StraightAlphaInput", straight)]}}


class SpineExportTests(unittest.TestCase):
    def test_binary_hash_can_start_with_json_brace(self):
        data = bytes.fromhex("7bd51f2471520b1e") + b"\x074.3.23"
        self.assertEqual(_skeleton_format(data), ("binary", "4.3.23"))

    def test_invalid_json_skeleton_keeps_explicit_error(self):
        with self.assertRaisesRegex(ValueError, "JSON 缺少有效的 Spine 版本"):
            _skeleton_format(b'{"skeleton":{"spine":"invalid"}}')
        with self.assertRaises(json.JSONDecodeError):
            _skeleton_format(b'{"skeleton":')

    def export_fixture(self, root, by_manifest, page_size, page_name="page", playback="legacy",
                       variant_atlas=False):
        prefab_cab = SimpleNamespace(name="CAB-PREFAB", externals=[SimpleNamespace(path="archive:/CAB-RESOURCE")])
        resource_cab = SimpleNamespace(name="CAB-RESOURCE", externals=[])
        manifest_cab = SimpleNamespace(name="CAB-MANIFEST", externals=[])
        name = "skin_asmr"
        (root / "spinepainting").mkdir()
        output = root / "output"
        output.mkdir()
        prefab = root / "spinepainting" / name
        dependency = "spinepainting/referenced_payload" if by_manifest else "spinepainting/skin_res"
        resource = root / dependency
        manifest_path = root / "dependencies"
        for path in (prefab, resource, manifest_path) if by_manifest else (prefab, resource):
            path.touch()
        root_transform = {"m_GameObject": pointer(10), "m_Father": pointer(0), "m_Children": [pointer(21)],
                          "m_LocalScale": {"x": 2, "y": 2, "z": 1}}
        part_transform = {"m_GameObject": pointer(11), "m_Father": pointer(20), "m_Children": [],
                          "m_AnchoredPosition": {"x": 2, "y": 3}}
        animation_settings = {"m_GameObject": pointer(11), "skeletonDataAsset": pointer(1, 1),
                              "initialSkinName": "default", "startingAnimation": "normal", "startingLoop": 1}
        data = b'{"skeleton":{"spine":"3.8.99"},"bones":[{"name":"root"}]}'
        atlas = (f"\n{page_name}.png\nsize: {page_size[0]}, {page_size[1]}\nformat: RGBA8888\n"
                 "root\n  rotate: false\n\nsecond.png\nsize: 2, 3\nformat: RGBA8888\n").encode()
        packages = {
            prefab: [Object(prefab_cab, 10, "GameObject", "prefab"),
                     Object(prefab_cab, 11, "GameObject", "part"),
                     Object(prefab_cab, 20, "RectTransform", tree=root_transform),
                     Object(prefab_cab, 21, "RectTransform", tree=part_transform),
                     Object(prefab_cab, 22, "MonoBehaviour", tree=animation_settings)],
            resource: [Object(resource_cab, 1, "MonoBehaviour", tree={"skeletonJSON": pointer(2),
                                                                      "atlasAssets": [pointer(3)], "scale": .01}),
                       Object(resource_cab, 2, "TextAsset", "raw_skeleton", value=data),
                       Object(resource_cab, 3, "MonoBehaviour", "raw_skeleton_Atlas",
                              tree={"atlasFile": pointer(4), "materials": [pointer(7), pointer(5), pointer(9)]}),
                       Object(resource_cab, 4, "TextAsset", "raw_skeleton.atlas" if variant_atlas else "skin.atlas", value=atlas),
                       Object(resource_cab, 5, "Material", "pageMaterial", tree=atlas_material(6, 0)),
                       Object(resource_cab, 6, "Texture2D", page_name, value=(2, 2)),
                       Object(resource_cab, 7, "Material", "secondMaterial", tree=atlas_material(8, 1)),
                       Object(resource_cab, 8, "Texture2D", "second", value=(2, 3)),
                       Object(resource_cab, 9, "Material", "extraMaterial", tree=atlas_material(10, 0)),
                       Object(resource_cab, 10, "Texture2D", "extra", value=(9, 9))],
            manifest_path: [Object(manifest_cab, 1, "MonoBehaviour", "dependencies",
                                   {"m_Keys": [f"spinepainting/{name}"],
                                    "m_Values": [{"m_Dependencies": [dependency]}]})],
        }
        if variant_atlas:
            packages[resource][0].tree["atlasAssets"] = [pointer(60)]
            packages[resource].extend([
                Object(resource_cab, 60, "MonoBehaviour", "raw_skeleton_hx_Atlas", tree={"atlasFile": pointer(61)}),
                Object(resource_cab, 61, "TextAsset", "raw_skeleton_hx.atlas", value=b"page_hx.png\n"),
            ])
        if playback != "legacy":
            data = data.replace(b"3.8.99", b"4.3.23")
            packages[resource][1].value = data
            del animation_settings["startingAnimation"], animation_settings["startingLoop"]
            animation_settings["m_Script"] = pointer(30)
            actor = {"m_GameObject": pointer(11), "m_Script": pointer(31, 1), "m_Enabled": 1,
                     "animationName": "stand", "loop": 1, "timeScale": .75}
            packages[resource].append(Object(resource_cab, 31, "MonoScript", tree={"m_ClassName": "SkeletonAnimation"}))
            packages[prefab].extend([
                Object(prefab_cab, 30, "MonoScript", tree={"m_ClassName": "SkeletonGraphic"}),
                Object(prefab_cab, 31, "MonoScript", tree={"m_ClassName": "UnrelatedAnimation"}),
                Object(prefab_cab, 32, "MonoBehaviour", tree=dict(actor, m_Script=pointer(31), animationName="unrelated")),
                Object(prefab_cab, 33, "MonoBehaviour", tree=dict(actor, m_GameObject=pointer(10), animationName="root")),
                Object(prefab_cab, 34, "MonoBehaviour", tree=dict(actor, m_Enabled=0, animationName="disabled")),
            ])
            if playback in ("split", "ambiguous"):
                packages[prefab].append(Object(prefab_cab, 35, "MonoBehaviour", tree=actor))
            if playback == "ambiguous":
                packages[prefab].append(Object(prefab_cab, 36, "MonoBehaviour", tree=dict(actor, animationName="other")))

        def load(path):
            objects = packages[Path(path)]
            return SimpleNamespace(objects=objects), {obj.path_id: obj for obj in objects}

        with (patch("painting_restore.spine_assets.rendering._load_ab", side_effect=load),
              patch("UnityPy.load", return_value=SimpleNamespace(objects=packages[manifest_path]))):
            issues = export_spine(SimpleNamespace(root=root), name, lambda _: None, output, [])
        return output, issues, data, atlas, dependency

    def test_follows_cab_and_matches_atlas_materials_by_name(self):
        for by_manifest in (True, False):
            with self.subTest(by_manifest=by_manifest), TemporaryDirectory() as directory:
                output, issues, data, atlas, dependency = self.export_fixture(Path(directory), by_manifest, (2, 2))
                self.assertEqual(issues, [])
                self.assertEqual((output / "raw_skeleton.json").read_bytes(), data)
                self.assertEqual((output / "skin.atlas").read_bytes(), atlas)
                self.assertEqual({file.name for file in output.iterdir()},
                                 {"raw_skeleton.json", "skin.atlas", "page.png", "second.png",
                                  "parts.json", "manifest.json"})
                part, = json.loads((output / "parts.json").read_text(encoding="utf8"))["parts"]
                self.assertEqual([node["name"] for node in part["transforms"]], ["prefab", "part"])
                self.assertEqual(part["starting_animation"], "normal")
                self.assertTrue(part["starting_loop"])
                self.assertEqual(part["spine_version"], "3.8.99")
                self.assertEqual([(page["size"], page["premultiplied_alpha"]) for page in part["atlases"][0]["pages"]],
                                 [([2, 2], True), ([2, 3], False)])
                manifest = json.loads((output / "manifest.json").read_text(encoding="utf8"))
                self.assertEqual({item["source_bundle"] for item in manifest["files"]}, {dependency})

    def test_reports_atlas_size_mismatch(self):
        with TemporaryDirectory() as directory:
            output, issues, *_ = self.export_fixture(Path(directory), False, (4, 4))
            self.assertIn("page.png", issues[0])
            self.assertFalse((output / "parts.json").exists())

    def test_uses_matching_original_atlas_when_prefab_links_variant(self):
        with TemporaryDirectory() as directory:
            output, issues, data, atlas, _ = self.export_fixture(Path(directory), False, (2, 2), variant_atlas=True)
            self.assertEqual(issues, [])
            self.assertEqual((output / "raw_skeleton.atlas").read_bytes(), atlas)
            self.assertEqual((output / "raw_skeleton.json").read_bytes(), data)
            self.assertEqual({file.name for file in output.glob("*.png")}, {"page.png", "second.png"})
            self.assertFalse(any("_hx" in file.name for file in output.iterdir()))

    def test_rejects_variant_page_without_matching_original(self):
        with TemporaryDirectory() as directory:
            output, issues, *_ = self.export_fixture(Path(directory), False, (2, 2), "page_hx2")
            self.assertIn("page_hx2.png", issues[0])
            self.assertFalse((output / "page_hx2.png").exists())

    def test_rejects_censored_prefab_before_opening_bundles(self):
        with self.assertRaisesRegex(ValueError, "不在支持的导出范围"):
            export_spine(SimpleNamespace(root=Path(".")), "skin_hx", lambda _: None, None, [])

    def test_rejects_atlas_page_outside_export_folder(self):
        with TemporaryDirectory() as directory:
            output, issues, *_ = self.export_fixture(Path(directory), False, (2, 2), "../escape")
            self.assertIn("../escape.png", issues[0])
            self.assertFalse((output.parent / "escape.png").exists())

    def test_reads_unambiguous_enabled_spine_43_animation_on_renderers_game_object(self):
        for mode, expected in (("split", ("stand", True, .75)), ("disabled", (None, False, None)),
                               ("ambiguous", (None, False, None))):
            with self.subTest(mode=mode), TemporaryDirectory() as directory:
                output, issues, *_ = self.export_fixture(Path(directory), False, (2, 2), playback=mode)
                self.assertEqual(issues, [])
                part, = json.loads((output / "parts.json").read_text(encoding="utf8"))["parts"]
                self.assertEqual(part["spine_version"], "4.3.23")
                self.assertEqual((part["starting_animation"], part["starting_loop"], part["time_scale"]), expected)


if __name__ == "__main__":
    unittest.main()
