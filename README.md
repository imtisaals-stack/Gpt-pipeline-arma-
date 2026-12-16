# GPT Pipeline Arma

Windows desktop workbench for a staged Arma 3 asset-preparation workflow.

## Current scope
- PySide6 GUI with Workbench and External Tools settings.
- Persistent, user-configurable Blender and output paths.
- Blender background import of OBJ/FBX and vertex/normal extraction to NPZ.
- Coarse heuristic point labels, with optional PyTorch checkpoint support.
- JSON memory-point *reference data* and starter config.cpp/RVMAT files.
- Pipeline report, unit tests, mocked integration tests, and an opt-in real-Blender test.

## Explicit limitations
This version does **not** generate a valid Arma P3D, create a memory LOD, build a PBO, or convert textures to PAA. Memory points are exported as JSON only. The PAA-to-PNG project integration is deferred until its interface is provided. The default segmentation is heuristic, not trained AI.

Blender is an external dependency and must be installed separately. Its executable path is configurable in the application.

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

The standard test suite mocks Blender's process boundary and checks timeout, exit-code, missing-output, malformed-output, configuration persistence, and pipeline failure reporting. To run a real Blender integration test, set the executable path first:

```powershell
$env:BLENDER_EXECUTABLE = "C:\Program Files\Blender Foundation\Blender 4.5\blender.exe"
python -m pytest -q tests/test_blender_runtime.py
```

The real integration test imports a minimal OBJ fixture and validates the generated NPZ. It is skipped by default when `BLENDER_EXECUTABLE` is not set. It does not yet validate FBX import or Arma toolchain output.

## Build
Run `build_windows.bat`. It creates a PyInstaller one-folder build for diagnosis. A single-file EXE is deliberately deferred until runtime testing is successful. Blender is not bundled.
