# GPT Pipeline Arma

Windows desktop workbench for a staged Arma 3 asset-preparation workflow.

## Current scope
- PySide6 GUI with Workbench and External Tools settings.
- Persistent, user-configurable Blender and output paths.
- Blender background import of OBJ/FBX and vertex/normal extraction to NPZ.
- Coarse heuristic point labels, with optional PyTorch checkpoint support.
- JSON memory-point *reference data* and starter config.cpp/RVMAT files.
- Pipeline report, unit tests, and Windows build script.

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
python -m compileall -q armaforge main.py
python -m pytest -q
```

## Build
Run `build_windows.bat`. It creates a PyInstaller one-folder build for diagnosis. A single-file EXE is deliberately deferred until runtime testing is successful. Blender is not bundled.
