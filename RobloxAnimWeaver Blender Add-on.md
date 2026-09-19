# RobloxAnimWeaver Blender Add-on

A Blender 5.2.2 add-on for importing animation packages exported by the Roblox Animation JSON Exporter plugin.

## What it does

The Roblox plugin saves a package containing the complete animation JSON split across safe Roblox `ModuleScript` parts. This add-on reads the saved `.rbxmx` package, reconstructs the JSON automatically, and creates a Blender action on an armature. Users do not need to copy JSON, concatenate parts, or edit files by hand.

## Requirements

- Blender **5.2.2** or a compatible Blender 5.2 release.
- The Roblox Animation JSON Exporter Studio plugin.
- An armature whose bone names match the Roblox pose names.
- A `.rbxmx` package saved with the Roblox plugin's **Save Blender Package** button.

## Installation

1. Download `RobloxAnimWeaver-BlenderAddon.zip` from the repository's Releases page, or download this repository as a ZIP.
2. In Blender, open **Edit > Preferences > Add-ons**.
3. Choose **Install...** and select the ZIP file. Do not unzip it first when installing the release ZIP.
4. Enable **Roblox AnimWeaver Animation Importer**.

## Export from Roblox Studio

1. Load an animation in the Roblox Animation JSON Exporter plugin.
2. Click **Save Blender Package**.
3. Save the generated package with an `.rbxmx` extension.
4. In Blender, select the destination armature.

## Import into Blender

Use either method:

- **File > Import > Roblox AnimWeaver Package (.rbxmx)**
- Open the 3D View sidebar with **N**, select the **AnimWeaver** tab, and click **Import Roblox Animation Package**.

The importer creates and assigns a new action to the active or selected armature. If no armature is selected, it uses the first armature in the scene. The file dialog includes options for action name, frame rate, scale, and depth-axis conversion.

## Coordinate and rig notes

Roblox uses Y-up coordinates and Blender uses Z-up coordinates. The importer applies a basis conversion and flips the depth axis by default. If the result is mirrored or faces the wrong direction for a custom rig, disable **Flip Depth Axis** and try again.

The exporter stores pose names from Roblox. Bone names must match those pose names for animation channels to be created. Missing bones are reported as a warning; valid matching bones are still imported.

The importer currently targets traditional Roblox `KeyframeSequence` animation data. Curve-based clips, constraints, IK controls, and rig-specific rest-pose offsets may require an additional retargeting step.

## Development

The add-on is intentionally a single-file Blender package. The entry point is `__init__.py`. To test locally, install the repository ZIP or place the folder in Blender's add-ons directory and enable it from Preferences.

## License

MIT. See [LICENSE](LICENSE).
