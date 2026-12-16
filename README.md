# GPT Pipeline Arma

Windows desktop workbench for a staged Arma 3 asset-preparation workflow.

## Current scope
- PySide6 Essentials desktop GUI with Workbench and External Tools settings.
- Persistent, user-configurable Blender executable, output paths, model forward/up axes, and unit scale factor.
- Blender background import of OBJ/FBX and world-space vertex/normal extraction.
- Blender-to-application mesh transfer uses a compact binary interchange file; NumPy is required only by the main application, not Blender's bundled Python.
- Output NPZ validation, subprocess timeout/error handling, and pipeline failure reports.
- Coordinate-frame-aware spatial region labels, with optional PyTorch checkpoint support; axis mapping and scale are configurable in the UI.
- JSON region-centroid reference data, segmentation metadata, and starter config.cpp/RVMAT files.
- Unit tests, mocked integration tests, GUI construction tests, and real Blender OBJ/FBX integration tests.

## Explicit limitations
This version does **not** generate a valid Arma P3D, create a memory LOD, build a PBO, or convert textures to PAA. Memory points are exported as JSON only. The PAA-to-PNG project integration is deferred until its interface is provided. The default segmentation is heuristic, not trained AI. It assumes +Y forward and +Z up by default, but both axes can be changed under External Tools. The model scale factor defaults to 1.0; use 0.01 when converting centimetre-sized source coordinates to metres. Region centroids remain in the original Blender world-space coordinates. OBJ and FBX import are tested, but that does not validate Arma toolchain output.

Blender is an external dependency and must be installed separately. Its executable path is configurable in the application and can be left blank until you configure it.

## Install
```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
python main.py
```

Choose Blender's executable under **External Tools**, choose an OBJ/FBX, then run the pipeline.

## Checks
```powershell
python -m compileall -q armaforge main.py tests
python -m pytest -q
```

The Windows test suite mocks Blender's process boundary and checks timeout, exit-code, missing-output, malformed-output, stale-output, configuration persistence, GUI construction, and pipeline failure reporting.

To run real Blender integration tests on your own machine, set the executable path first:

```powershell
$env:BLENDER_EXECUTABLE = "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe"
python -m pytest -q tests/test_blender_runtime.py
```

The real integration tests import a minimal OBJ fixture and generate/import a test FBX. They are skipped by default when `BLENDER_EXECUTABLE` is not set. GitHub Actions runs these tests against the official Blender 4.5 LTS Linux build as a separate integration job.

## Build
Run `build_windows.bat`. It creates a PyInstaller one-folder build for diagnosis. A single-file EXE is deliberately deferred until the Windows runtime and packaging checks are complete. Blender is not bundled.
