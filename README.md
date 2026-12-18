# GPT Pipeline Arma

## Blender 2.79b compatibility branch

This branch targets the Windows 8.1 desktop build and Blender 2.79b specifically. Blender 2.79b is used as an external executable; the desktop application itself uses 64-bit Python 3.9 and PySide2 on Windows 8.1.

**Target workflow:** OBJ/FBX import and mesh extraction in Blender 2.79b, coordinate-aware segmentation, legacy ArmAToolbox/O2Script P3D export, and generation of editable config/material source files. The Blender 2.79b exporter supports Visual and convex-hull Geometry LODs only; it does not support reference-MLOD fitting/copying or specialized LOD generation. GitHub Actions includes real Blender 2.79b OBJ/FBX runtime coverage; successful CI does not replace inspecting an exported P3D in Object Builder.


Windows desktop workbench for a staged Arma 3 asset-preparation workflow.

## Current scope
- PySide6 Essentials desktop GUI with Workbench and External Tools settings.
- Persistent, user-configurable Blender executable, output paths, model forward/up axes, unit scale factor, Geometry LOD total mass, legacy ArmAToolbox 2.7x ZIP and O2Script.exe. No modern Object Builder add-on ZIP, Addon Builder, Binarize.exe or signing key is requested.
- Blender background import of OBJ/FBX and world-space vertex/normal extraction.
- Blender-to-application mesh transfer uses a compact binary interchange file; NumPy is required only by the main application, not Blender's bundled Python.
- Output NPZ validation, subprocess timeout/error handling, and pipeline failure reports.
- Coordinate-frame-aware spatial region labels, with optional PyTorch checkpoint support; axis mapping and scale are configurable in the UI.
- JSON region-centroid reference data, segmentation metadata, configurable config.cpp/model.cfg generation, RVMAT templates, and explicit Blender material-name to Arma PAA/RVMAT assignment with P3D round-trip checks.
- Stage-milestone progress reporting, safe-boundary cancellation, and a single-file Windows EXE build with a startup smoke test.
- Unit tests, mocked integration tests, GUI construction tests, and real Blender OBJ/FBX and MLOD P3D integration tests, including Visual and Geometry LOD round-trip checks.

## Explicit limitations
Reference fitting is bounding-box and pivot based, not semantic weapon-part registration. Uniform scaling preserves proportions and matches the largest dimension; Exact XYZ matches all three dimensions but may distort the model. Neither mode infers weapon orientation from geometry. Visual LODs are decimated starting points and require visual/topology review.

Geometry LOD and Fire Geometry use one convex hull per disconnected source mesh island. This preserves separate loose parts but does not preserve concavities within a connected island; manually refine collision geometry, mass distribution and component selections in Object Builder before release. Shadow Volume generation is opt-in and creates an inset, triangulated, sharp-edged convex hull proxy. Its Object Builder LOD type is Shadow Volume (enum 4) with resolution 0, corresponding to Arma's Shadow Volume 0 signature 10000. It is not a hand-optimized silhouette; inspect it in Object Builder and in-game. Selective reference copying is opt-in for Geometry (6), Roadway (2), Land Contact (3), Paths (4), Memory (9), Fire Geometry (15), Hitpoints (16), View Geometry (32) and supported Shadow Volume resolutions. Copied Geometry must already contain a valid Component01 selection and non-zero a3ob_mass data. Reference Memory LOD copying cannot be combined with newly supplied Memory LOD points.

Memory LOD points are user-supplied coordinates, not automatically detected semantic points. The exporter does not generate Land Contact, Hitpoints, View Geometry, Roadway or Paths from scratch. P3D material assignment requires an explicit mapping from each source Blender material name to its Arma PAA texture and RVMAT virtual paths; the application does not infer material intent from image files. Custom RVMATs and addon-local textures must be staged through the configuration mapping, and their paths are checked before packaging. RVMAT shader stages and material appearance still require in-game review.

The config.cpp and model.cfg generators create editable starter templates, not guaranteed drop-in game classes. Parent classes, requiredAddons, skeletons, sections, animation sources and selection names must match the target game/mod and actual P3D. The PAA converter and Arma 3 Tools are external dependencies and must be configured by the user. Addon Builder packaging is covered by mocked tests; an actual local PBO build, Binarize log review and Arma 3 in-game validation still require the user's installed Arma 3 Tools and game. The output is an editable MLOD starting point, not a finished game-ready weapon model.

The default segmentation is heuristic, not trained AI or semantic weapon-part recognition. Visual LOD reduction uses default ratios of 0.5 and 0.25 in addition to the full-resolution mesh; the export function accepts custom strictly descending ratios. The model assumes +Y forward and +Z up by default, but both axes can be changed under External Tools. The model scale factor defaults to 1.0; use 0.01 when converting centimetre-sized source coordinates to metres. Region centroids remain in the original Blender world-space coordinates.

Blender is an external dependency and must be installed separately. Its executable path is configurable in the application and can be left blank until you configure it.

For this Blender 2.79b branch, configure only the legacy **ArmAToolbox Blender 2.7x ZIP** from the [blender27x branch](https://github.com/AlwarrenSidh/ArmAToolbox/tree/blender27x) and the full path to **O2Script.exe**. Both are required for P3D export. The Arma 3 Object Builder Blender add-on ZIP is not needed.
## Install
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

Choose Blender's executable under **External Tools**, select the exporter appropriate to that Blender version (modern A3OB ZIP, or legacy ArmAToolbox ZIP plus O2Script.exe for Blender 2.79b), choose an OBJ/FBX, then run the pipeline.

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



## Separate Windows 8.1 compatibility build

The standard build above remains the PySide6 / Qt 6 build for modern Windows. Windows 8.1 is supported through a separate legacy target using **64-bit Python 3.9, PySide2 5.15.2.1 and Qt 5.15.2**. The application selects the installed Qt binding through `armaforge.qt_compat`; the modern build continues to use PySide6.

On a Windows 8.1 machine, install 64-bit Python 3.9, then run:

```bat
build_windows_win81.bat
```

This creates `dist\\GPT-Pipeline-Arma-Win81.exe`. The dedicated GitHub Actions job also tests the UI and Python suite under PySide2, builds the EXE, and publishes an artifact named `GPT-Pipeline-Arma-windows81-exe`.

The CI runner itself is a modern Windows host, not Windows 8.1. Qt 5.15.2 is the Windows 8.1-compatible runtime target, but the final EXE still requires a real Windows 8.1 launch test before compatibility can be claimed as fully verified. Python 3.9 and Qt 5.15 are legacy dependencies and should be isolated to this build; do not replace the modern PySide6 requirements.

## Arma addon configuration generator
The pipeline generates editable `config.cpp`, `model.cfg`, an RVMAT, and `memory_points.json`. Configure the JSON editor under **External Tools → Arma addon config / model.cfg options**. Supported asset types are `generic`, `static_object`, `vehicle_component`, `weapon`, and `magazine`. The JSON can set `class_name`, `parent_class`, `display_name`, `model_path`, `addon_prefix` (default `armaforge/addon`), `required_addons`, hidden selections/textures/materials (`hiddenSelectionsMaterials[]`), skeleton name/bones, model sections, animation source classes and animation definitions. It can also define `p3d_materials` (exact Blender material name → Arma virtual PAA texture and RVMAT paths) and `rvmat_files` (addon-relative RVMAT destination → local source file). Animation entries support `rotation`, `translation`, and `hide`; selection, source, axis, limits and endpoints must match the actual P3D and game animation sources.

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



P3D material example (the source OBJ/FBX must contain a Blender material named exactly `Body`):
```json
{
  "p3d_materials": {
    "Body": {
      "texture": "\\\\armaforge\\\\addon\\\\ArmaForge\\\\textures\\\\body_co.paa",
      "rvmat": "\\\\armaforge\\\\addon\\\\ArmaForge\\\\materials\\\\body.rvmat"
    }
  },
  "rvmat_files": {
    "ArmaForge/materials/body.rvmat": "C:\\\\ArmaForgeAssets\\\\body.rvmat"
  }
}
```

The texture and RVMAT values are Arma virtual paths inside the configured PBO prefix. The `rvmat_files` key is the destination relative to that prefix; its value is the local RVMAT file to copy. PBO staging verifies that addon-local `hiddenSelectionsTextures[]`, `hiddenSelectionsMaterials[]`, P3D material mappings and RVMAT texture-stage references resolve to staged files. External absolute game/mod paths outside the configured prefix are left as external references.

These are editable starter configs, not guaranteed drop-in game classes. Parent classes and required addon dependencies must exist in the target game/mod. Animation sources must be defined by the inherited or custom weapon configuration; bone names, axes, sections and selections must exist in the P3D. Verify all generated configs with Arma tools and in-game testing.

## Optional PAA / PNG conversion stage
The separate [PAA-to-PNG converter](https://github.com/imtisaals-stack/PAA-to-Png) now has a command-line mode in addition to its desktop UI. Build its Windows x64 executable, then configure **PAA converter executable**, **Texture source directory**, and enable **Texture conversion** under External Tools. The pipeline converts `.paa` to `.png` and `.png` to `.paa`, placing results under the project output's `textures` folder. Recursive folder scanning is optional. PNG-to-PAA supports Auto, DXT1, DXT5 and ARGB8888 through the companion converter.


## PBO packaging and binarization
This build intentionally does not request `AddonBuilder.exe`, `Binarize.exe`, a PBO project root or a signing key. It exports an editable MLOD P3D and generates config/material source files. You can review, pack and binarize those outputs later using your own Arma 3 Tools workflow. The pipeline does not create a PBO or ODOL.


## Reference MLOD features
Reference fitting, reference preview and selective reference LOD copying are not exposed in this Blender 2.79b build because the legacy exporter does not implement them.
