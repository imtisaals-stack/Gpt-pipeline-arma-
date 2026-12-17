# GPT Pipeline Arma

Windows desktop workbench for a staged Arma 3 asset-preparation workflow.

## Current scope
- PySide6 Essentials desktop GUI with Workbench and External Tools settings.
- Persistent, user-configurable Blender executable, output paths, model forward/up axes, unit scale factor, Geometry LOD total mass, optional P3D exporter ZIP, and optional reference MLOD P3D.
- Blender background import of OBJ/FBX and world-space vertex/normal extraction.
- Blender-to-application mesh transfer uses a compact binary interchange file; NumPy is required only by the main application, not Blender's bundled Python.
- Output NPZ validation, subprocess timeout/error handling, and pipeline failure reports.
- Coordinate-frame-aware spatial region labels, with optional PyTorch checkpoint support; axis mapping and scale are configurable in the UI.
- Optional reference MLOD inspection through Arma 3 Object Builder: extracts Visual LOD dimensions, bounding box, pivot origin, LOD inventory/resolutions, per-LOD bounds and named selections; the exporter can scale the source model either uniformly to the reference largest dimension or independently along X/Y/Z to match all three reference dimensions, align its pivot to the reference Visual LOD origin, and approximate the reference Visual LOD count/resolutions from its inventory.
- Optional Arma 3 Object Builder integration that exports an editable MLOD P3D with three generated Visual-resolution LODs (ratios 1.0, 0.5, 0.25), plus a convex-hull Geometry LOD with a Component01 selection and per-vertex mass distributed from a configurable total mass (default 1 kg); it re-imports the P3D and verifies the imported mass sum.
- Optional Arma 3 Object Builder integration that exports an editable MLOD P3D containing one Visual LOD and re-imports it to verify the result.
- JSON region-centroid reference data, segmentation metadata, configurable config.cpp/model.cfg generation, and RVMAT material templates.
- Stage-milestone progress reporting, safe-boundary cancellation, and a single-file Windows EXE build with a startup smoke test.
- Unit tests, mocked integration tests, GUI construction tests, and real Blender OBJ/FBX and MLOD P3D integration tests, including Visual and Geometry LOD round-trip checks.

## Explicit limitations
When a reference MLOD is supplied, its Visual LOD inventory and resolutions are used to choose the generated Visual LOD count/resolutions; decimation ratios are estimated from reference vertex counts and remain approximations. Reference matching offers two scaling modes: Uniform uses the largest bounding-box dimension and preserves source proportions; Exact XYZ independently scales each canonical axis to match all three reference bounding-box dimensions and may distort proportions. Both modes align the source pivot to the reference Visual LOD origin. Neither mode infers semantic weapon orientation from geometry. Selective reference copying is available for Geometry (6), Roadway (2), Land Contact (3), Paths (4), Memory (9), Fire Geometry (15), Hitpoints (16), and View Geometry (32); each option is independent and defaults off. Copied LODs retain their source geometry and named selections. The P3D exporter otherwise creates a **three-level Visual LOD set** by duplicating the imported mesh and applying Blender's Decimate modifier at configurable ratios. It also creates a **Geometry LOD** from the source mesh's convex hull, with a Component01 vertex selection and non-zero per-vertex mass. The Geometry LOD is a conservative collision proxy, not a detailed hitbox; inspect its fit and physical behavior in Object Builder and in-game. Visual LODs are starting points and require visual/topology review; they are not hand-optimized. Fire Geometry is opt-in and its single convex hull is only a coarse hitbox starter: it cannot preserve holes, concavities, or independently moving/penetrable parts. Refine it into appropriate components in Object Builder before gameplay use. Memory LOD is opt-in and accepts a JSON object mapping selection names to one coordinate `[x,y,z]` or multiple coordinates `[[x1,y1,z1],[x2,y2,z2]]`; coordinates are transformed using the configured source axes and scale. Reference LOD copying is opt-in and per-LOD. Geometry, Fire Geometry and Memory LOD copying replace the corresponding generated LOD; copied Geometry must already contain a valid Component01 selection and non-zero a3ob_mass data. Reference Memory LOD copying cannot be combined with newly supplied Memory LOD points in the same export. The exporter does not generate Land Contact, Hitpoints, View Geometry, Roadway or Paths LODs from scratch; it can copy supported instances from an editable reference MLOD. Shadow LOD generation/copying is not currently supported. It does not convert the editable source MLOD in-place; optional Addon Builder packaging can binarize the addon and produce a PBO when the external tool is configured. Optional PAA/PNG conversion is supported when the companion converter CLI is configured. The output is an editable P3D starting point, not a complete game-ready weapon model. Memory-point reference positions are still JSON centroids, not actual Arma memory points. Geometry LOD total mass is configured in kilograms under External Tools; mass is divided equally among convex-hull vertices and must remain at least 0.001 kg per vertex. Fire Geometry can be enabled with its checkbox. The optional reference MLOD path is configured under External Tools and must point to an editable MLOD P3D (ODOL is not supported). Memory LOD point selections are edited as JSON under External Tools; for example `{"muzzle":[0,0,1],"axis":[[0,0,0],[0,1,0]]}`. Imported materials may need texture paths and RVMAT configuration.

The default segmentation is heuristic, not trained AI or semantic weapon-part recognition. Visual LOD reduction currently uses fixed default ratios of 0.5 and 0.25 in addition to the full-resolution mesh; the export function accepts custom strictly descending ratios. It assumes +Y forward and +Z up by default, but both axes can be changed under External Tools. The model scale factor defaults to 1.0; use 0.01 when converting centimetre-sized source coordinates to metres. Region centroids remain in the original Blender world-space coordinates.

Blender is an external dependency and must be installed separately. Its executable path is configurable in the application and can be left blank until you configure it.

The P3D exporter uses the third-party **Arma 3 Object Builder** Blender add-on (GPL-3.0), which is not bundled in this repository. Download its ZIP from the [official releases page](https://github.com/MrClock8163/Arma3ObjectBuilder/releases/latest), then select that ZIP under **External Tools → Arma 3 Object Builder ZIP**. If the field is blank, the pipeline skips P3D export and still produces the other outputs.

The P3D exporter uses the third-party **Arma 3 Object Builder** Blender add-on (GPL-3.0), which is not bundled in this repository. Download its ZIP from the [official releases page](https://github.com/MrClock8163/Arma3ObjectBuilder/releases/latest), then select that ZIP under **External Tools → Arma 3 Object Builder ZIP**. If the field is blank, the pipeline skips P3D export and still produces the other outputs.

## Install
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

Choose Blender's executable under **External Tools**, optionally select the Arma 3 Object Builder ZIP, choose an OBJ/FBX, then run the pipeline.

## Checks
```powershell
python -m compileall -q armaforge main.py tests
python -m pytest -q
```

The Windows test suite mocks Blender's process boundary and checks timeout, exit-code, missing-output, malformed-output, stale-output, configuration persistence, GUI construction, coordinate-frame mapping, scale validation, P3D export integration, and pipeline failure reporting.

To run real Blender integration tests on your own machine, set the executable path first:

```powershell
$env:BLENDER_EXECUTABLE = "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe"
python -m pytest -q tests/test_blender_runtime.py
```

To run the real MLOD export round-trip test as well, set the add-on ZIP path:

```powershell
$env:A3OB_ADDON_ZIP = "C:\Tools\Arma3ObjectBuilder_2_5_1.zip"
python -m pytest -q tests/test_p3d_export_runtime.py
```

GitHub Actions runs real OBJ, FBX, and MLOD P3D round-trip tests against the official Blender 4.5 LTS build.

## Build

On Windows, run:

```powershell
.\\build_windows.bat
```

This creates and smoke-tests `dist\\GPT-Pipeline-Arma.exe` as a single-file executable. Blender and the optional Arma 3 Object Builder add-on ZIP remain external dependencies and are configured in the application.

The Workbench progress bar reports stage milestones (not continuous per-frame progress). Cancellation is requested at stage boundaries; an active Blender/export process is allowed to finish its current stage before the pipeline stops.

GitHub Actions also builds and smoke-tests the Windows EXE. It attempts to publish a short-lived workflow artifact; GitHub account artifact-storage quota can prevent that upload. If no artifact is attached to the run, build locally with the command above.


## Arma addon configuration generator
The pipeline generates editable `config.cpp`, `model.cfg`, an RVMAT, and `memory_points.json`. Configure the JSON editor under **External Tools → Arma addon config / model.cfg options**. Supported asset types are `generic`, `static_object`, `vehicle_component`, `weapon`, and `magazine`. The JSON can set `class_name`, `parent_class`, `display_name`, `model_path`, `addon_prefix` (default `armaforge/addon`), `required_addons`, hidden selections/textures, skeleton name/bones, model sections, animation source classes and animation definitions. Animation entries support `rotation`, `translation`, and `hide`; selection, source, axis, limits and endpoints must match the actual P3D and game animation sources.

Example weapon configuration:
```json
{
  "asset_type": "weapon",
  "class_name": "AF_Rifle",
  "parent_class": "Rifle_Base_F",
  "display_name": "ArmaForge Rifle",
  "model_path": "\\armaforge\\addon\\ArmaForge\\rifle.p3d",
  "required_addons": ["A3_Weapons_F"],
  "magazines": ["30Rnd_65x39_caseless_mag"],
  "skeleton_bones": [["bolt", ""], ["bolt_axis", ""]],
  "sections": ["body", "bolt"],
  "animation_sources": [{"name": "bolt_user", "source": "user", "anim_period": 0.2}],
  "animations": [
    {"name": "bolt_action", "type": "translation", "source": "reload", "selection": "bolt", "axis": "bolt_axis", "start_value": 0, "end_value": -0.1}
  ]
}
```

These are editable starter configs, not guaranteed drop-in game classes. Parent classes and required addon dependencies must exist in the target game/mod. Animation sources must be defined by the inherited or custom weapon configuration; bone names, axes, sections and selections must exist in the P3D. Verify all generated configs with Arma tools and in-game testing.

## Optional PAA / PNG conversion stage
The separate [PAA-to-PNG converter](https://github.com/imtisaals-stack/PAA-to-Png) now has a command-line mode in addition to its desktop UI. Build its Windows x64 executable, then configure **PAA converter executable**, **Texture source directory**, and enable **Texture conversion** under External Tools. The pipeline converts `.paa` to `.png` and `.png` to `.paa`, placing results under the project output's `textures` folder. Recursive folder scanning is optional. PNG-to-PAA supports Auto, DXT1, DXT5 and ARGB8888 through the companion converter.


## Optional addon staging, binarization and PBO packaging
Enable **Build and binarize an Arma PBO** and select the installed `AddonBuilder.exe`. The pipeline stages `config.cpp`, `model.cfg`, the exported P3D, RVMAT files, the `$PBOPREFIX$` file and available PAA textures into an addon source folder, then calls Addon Builder in command-line mode. Configure the virtual prefix (default `armaforge/addon`), optional project root, optional Binarize executable override and optional `.biprivatekey` signing key. Binarization is the default; **Pack only** adds `-packonly` and deliberately skips binarization. The resulting PBO is placed under `output/pbo`.

Addon Builder is part of Arma 3 Tools and must be installed separately. This is an external tool integration; the application does not bundle Arma 3 Tools or signing keys. Verify the PBO in the game and inspect Binarize logs before release. The generated starter config may still need asset-specific inheritance, dependencies, texture/material paths and animation-source definitions.


## Reference fit preview
Select an OBJ/FBX in the Workbench, configure Blender, the Object Builder add-on ZIP and a reference MLOD P3D, then use **Preview reference fit**. The background preview reports source, reference and predicted bounding-box dimensions plus X/Y/Z scale multipliers before the export run. Uniform mode preserves proportions; Exact XYZ matches the three axis-aligned bounds and may distort them. The preview is a bounding-box calculation, not semantic alignment of parts such as muzzle, grip, magazine or barrel.


### Selective reference LOD copying
Under **External Tools → Optional reference MLOD**, enable only the specialized LOD types you want to reuse. Every checkbox defaults OFF. Supported copy types are Geometry (6), Roadway (2), Land Contact (3), Paths (4), Memory (9), Fire Geometry (15), Hitpoints (16), and View Geometry (32). The exporter imports the reference MLOD, duplicates only selected LOD objects (including their vertex groups/named selections), removes temporary imported objects, and validates that selected LOD types survive the output P3D round-trip. Geometry copying requires a valid Component01 and per-vertex mass layer in the reference. Memory LOD copying and user-supplied Memory points are mutually exclusive. Visual LODs are still generated from the source model; reference Visual geometry is not copied.
