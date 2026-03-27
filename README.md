# Blend Diff

Visual diff between two versions of a Blender scene, powered by git history.

Blend Diff extracts a `.blend` file from a git commit and compares it with the current scene, highlighting changes with color-coded wireframes:

- **Grey** — unchanged geometry
- **Green** — new/moved vertices (current version)
- **Red** — old positions (previous version)

![Diff view — color-coded wireframe comparison](screenshots/diff_view.png)

## Requirements

- Blender 4.0+
- Git installed and available in PATH
- `.blend` file tracked in a git repository

## Installation

1. Download `blend_diff_addon.py`
2. In Blender: **Edit → Preferences → Add-ons → Install…**
3. Select `blend_diff_addon.py` and enable the addon

## Usage

1. Open a `.blend` file that is tracked in git
2. Open the **N Panel** (sidebar) → **Diff** tab
3. Select a commit from the dropdown or type a git ref (e.g. `HEAD~1`, branch name, commit hash)
4. Adjust tolerance if needed (default: 0.05 mm)
5. Click **Uruchom Diff**

A new scene called **DIFF** is created with the comparison. Use the panel buttons to switch between the DIFF scene and your working scene.

| Panel — main scene | Panel — DIFF scene |
|---|---|
| ![Panel main](screenshots/panel_main_scene.png) | ![Panel diff](screenshots/panel_diff_scene.png) |

## Standalone script

`blend_diff.py` is a standalone version that can be run directly in Blender's script editor or via MCP (`execute_blender_code`). Edit the `OLD_BLEND_PATH` variable at the top before running.

## How it works

1. Extracts the selected commit's `.blend` to a temp file via `git show`
2. Loads mesh data from the old version using `bpy.data.libraries.load()`
3. Matches objects between versions by vertex count and centroid proximity
4. Compares vertex positions within the configured tolerance
5. Builds edge-only objects in a separate DIFF scene, colored by change status

## License

MIT
