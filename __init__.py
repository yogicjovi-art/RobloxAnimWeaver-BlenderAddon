bl_info = {
    "name": "RobloxAnimWeaver Animation Importer",
    "author": "yogicjovi-art",
    "version": (1, 0, 0),
    "blender": (5, 2, 0),
    "location": "File > Import > Roblox AnimWeaver Package",
    "description": "Import animation packages exported by the Roblox AnimJSON exporter.",
    "category": "Animation",
}

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, StringProperty
from bpy.types import Operator, Panel
from bpy_extras.io_utils import ImportHelper
from mathutils import Matrix, Vector


# Roblox's package exporter stores each JSON chunk in a ModuleScript Source as:
# return [=[ ...chunk... ]=]
_LONG_STRING_RE = re.compile(r"^\s*return\s+\[(=*)\[\n(.*?)\n\]\1\]\s*$", re.DOTALL)
_PART_RE = re.compile(r"^Part_(\d+)$", re.IGNORECASE)


def _xml_local_name(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _property_name(element):
    return element.attrib.get("name", "").lower()


def _read_rbxmx_sources(path):
    """Return {ModuleScriptName: Source} from text RBXMX XML."""
    root = ET.parse(path).getroot()
    sources = {}
    for item in root.iter():
        if _xml_local_name(item.tag) != "item":
            continue
        if item.attrib.get("class", "").lower() != "modulescript":
            continue
        name = None
        source = None
        for prop in item:
            if _xml_local_name(prop.tag) not in {"string", "protectedstring", "cdata"}:
                continue
            value = prop.text or ""
            prop_name = _property_name(prop)
            if prop_name == "name":
                name = value
            elif prop_name == "source":
                source = value
        if name and source is not None:
            sources[name] = source
    if not sources:
        raise ValueError("No ModuleScript Source properties were found in this RBXMX file.")
    return sources


def _extract_module_string(source):
    match = _LONG_STRING_RE.match(source)
    if not match:
        raise ValueError("A package part does not contain the expected ModuleScript string format.")
    return match.group(2)


def _load_animation_json(path):
    sources = _read_rbxmx_sources(path)
    parts = []
    for name, source in sources.items():
        match = _PART_RE.match(name)
        if match:
            parts.append((int(match.group(1)), _extract_module_string(source)))
    if not parts:
        raise ValueError("No Part_### animation chunks were found.")
    parts.sort(key=lambda pair: pair[0])
    expected = list(range(1, len(parts) + 1))
    actual = [number for number, _ in parts]
    if actual != expected:
        raise ValueError(f"Animation package parts are incomplete: found {actual}, expected {expected}.")
    text = "".join(chunk for _, chunk in parts)
    data = json.loads(text)
    if not isinstance(data, dict) or not isinstance(data.get("Keyframes"), list):
        raise ValueError("The package JSON is not a Roblox keyframe animation.")
    return data


def _iter_poses(poses):
    for pose in poses or []:
        yield pose
        yield from _iter_poses(pose.get("Subposes", []))


def _flatten_keyframe_poses(keyframe):
    return list(_iter_poses(keyframe.get("Poses", [])))


def _roblox_cframe_to_blender(pose, scale, negate_depth):
    values = pose.get("CFrame")
    if not isinstance(values, list) or len(values) != 12:
        raise ValueError(f"Pose {pose.get('Name', '<unnamed>')} has an invalid CFrame.")
    x, y, z, r00, r01, r02, r10, r11, r12, r20, r21, r22 = values
    # Roblox is Y-up; Blender is Z-up. This basis conversion is deliberately
    # centralized so it can be adjusted if a rig uses a different convention.
    depth = -1.0 if negate_depth else 1.0
    basis = Matrix(((1, 0, 0), (0, 0, depth), (0, 1, 0)))
    roblox_rotation = Matrix(((r00, r01, r02), (r10, r11, r12), (r20, r21, r22)))
    blender_rotation = basis @ roblox_rotation @ basis.inverted()
    location = (basis @ Vector((x, y, z))) * scale
    return location, blender_rotation.to_quaternion()


def _find_armature(context, name):
    if name:
        obj = bpy.data.objects.get(name)
        if obj and obj.type == "ARMATURE":
            return obj
    if context.object and context.object.type == "ARMATURE":
        return context.object
    for obj in context.selected_objects:
        if obj.type == "ARMATURE":
            return obj
    return next((obj for obj in bpy.data.objects if obj.type == "ARMATURE"), None)


def _make_action(armature, data, action_name, frame_rate, scale, negate_depth, missing_bones):
    action = bpy.data.actions.new(action_name)
    action.use_fake_user = True
    # Blender 5.2 supports assigning an Action directly to animation_data.action.
    if not armature.animation_data:
        armature.animation_data_create()
    armature.animation_data.action = action

    poses_by_name = {}
    for keyframe in data["Keyframes"]:
        for pose in _flatten_keyframe_poses(keyframe):
            poses_by_name.setdefault(pose.get("Name", ""), []).append((keyframe, pose))

    for bone_name, samples in poses_by_name.items():
        bone = armature.pose.bones.get(bone_name)
        if bone is None:
            if bone_name and bone_name not in missing_bones:
                missing_bones.append(bone_name)
            continue
        bone.rotation_mode = "QUATERNION"
        for keyframe, pose in samples:
            frame = float(keyframe.get("Time", 0.0)) * frame_rate + 1.0
            location, rotation = _roblox_cframe_to_blender(pose, scale, negate_depth)
            bone.location = location
            bone.rotation_quaternion = rotation
            bone.keyframe_insert(data_path="location", frame=frame, group=bone_name)
            bone.keyframe_insert(data_path="rotation_quaternion", frame=frame, group=bone_name)

    if action.frame_range[1] >= action.frame_range[0]:
        action.frame_start = 1
        action.frame_end = max(1, int(round(float(data.get("Length", 0)) * frame_rate + 1)))
    return action


class ROBLOXANIMWEAVER_OT_import_package(Operator, ImportHelper):
    bl_idname = "roblox_animweaver.import_package"
    bl_label = "Import Roblox Animation Package"
    bl_options = {"REGISTER", "UNDO"}

    filename_ext = ".rbxmx"
    filter_glob: StringProperty(default="*.rbxmx;*.rbxm", options={"HIDDEN"})
    armature_name: StringProperty(name="Armature", description="Armature object name; blank uses the active/selected armature")
    frame_rate: FloatProperty(name="Frame Rate", default=30.0, min=1.0, max=240.0)
    scale: FloatProperty(name="Scale", default=1.0, min=0.0001, max=1000.0)
    negate_depth: BoolProperty(name="Flip Depth Axis", default=True)
    action_name: StringProperty(name="Action Name", default="Roblox Animation")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "armature_name")
        layout.prop(self, "action_name")
        layout.prop(self, "frame_rate")
        layout.prop(self, "scale")
        layout.prop(self, "negate_depth")

    def execute(self, context):
        try:
            if Path(self.filepath).suffix.lower() != ".rbxmx":
                raise ValueError("This first version supports the text .rbxmx package exported by Roblox Studio. Use Save Blender Package and choose .rbxmx.")
            data = _load_animation_json(self.filepath)
            armature = _find_armature(context, self.armature_name)
            if not armature:
                raise ValueError("No armature found. Select an armature before importing or choose one in the file dialog.")
            context.scene.render.fps = int(round(self.frame_rate))
            missing = []
            action = _make_action(armature, data, self.action_name or data.get("Name", "Roblox Animation"), self.frame_rate, self.scale, self.negate_depth, missing)
            action["roblox_animation_name"] = data.get("Name", "")
            action["roblox_keyframe_count"] = len(data.get("Keyframes", []))
            action["roblox_source_file"] = str(Path(self.filepath).resolve())
            self.report({"INFO"}, f"Imported {len(data['Keyframes'])} keyframes into {armature.name}.")
            if missing:
                self.report({"WARNING"}, f"Skipped {len(missing)} bones not found on the armature.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class ROBLOXANIMWEAVER_PT_panel(Panel):
    bl_label = "Roblox AnimWeaver"
    bl_idname = "ROBLOXANIMWEAVER_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AnimWeaver"

    def draw(self, context):
        layout = self.layout
        layout.operator(ROBLOXANIMWEAVER_OT_import_package.bl_idname, icon="IMPORT")
        layout.label(text="Import a .rbxmx package from Roblox Studio.")
        layout.label(text="Select the target armature first.")


classes = (ROBLOXANIMWEAVER_OT_import_package, ROBLOXANIMWEAVER_PT_panel)


def menu_import(self, context):
    self.layout.operator(ROBLOXANIMWEAVER_OT_import_package.bl_idname, text="Roblox AnimWeaver Package (.rbxmx)")


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.TOPBAR_MT_file_import.append(menu_import)


def unregister():
    bpy.types.TOPBAR_MT_file_import.remove(menu_import)
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
