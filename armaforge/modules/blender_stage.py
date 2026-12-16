from __future__ import annotations

import json
import math
import subprocess
import tempfile
import zipfile
from pathlib import Path

import numpy as np


BLENDER_SCRIPT = r'''
import bpy
import json
import numpy as np

model_path = __MODEL_PATH__
output_path = __OUTPUT_PATH__
scale_factor = __SCALE_FACTOR__

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

extension = model_path.rsplit(".", 1)[-1].lower()
if extension == "obj":
    if hasattr(bpy.ops.wm, "obj_import"):
        bpy.ops.wm.obj_import(filepath=model_path)
    elif hasattr(bpy.ops.import_scene, "obj"):
        bpy.ops.import_scene.obj(filepath=model_path)
    else:
        raise RuntimeError("This Blender build has no OBJ import operator.")
elif extension == "fbx":
    if not hasattr(bpy.ops.import_scene, "fbx"):
        raise RuntimeError("This Blender build has no FBX import operator.")
    bpy.ops.import_scene.fbx(filepath=model_path)
else:
    raise RuntimeError("Only OBJ and FBX inputs are supported.")

objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not objects:
    raise RuntimeError("No mesh objects found after import.")

points, normals = [], []
depsgraph = bpy.context.evaluated_depsgraph_get()
for obj in objects:
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        world = evaluated.matrix_world.copy()
        normal_matrix = world.to_3x3().inverted().transposed()
        for vertex in mesh.vertices:
            co = world @ vertex.co
            normal = (normal_matrix @ vertex.normal).normalized()
            points.append((co.x * scale_factor, co.y * scale_factor, co.z * scale_factor))
            normals.append((normal.x, normal.y, normal.z))
    finally:
        evaluated.to_mesh_clear()

if not points:
    raise RuntimeError("No vertices extracted.")
np.savez_compressed(output_path,
    points=np.asarray(points, dtype=np.float32),
    normals=np.asarray(normals, dtype=np.float32))
with open(output_path + ".meta.json", "w", encoding="utf-8") as handle:
    json.dump({"mesh_objects": len(objects), "vertex_count": len(points),
               "blender_version": bpy.app.version_string}, handle, indent=2)
'''


def _make_script(model: Path, output: Path, scale: float) -> str:
    return (BLENDER_SCRIPT
            .replace("__MODEL_PATH__", json.dumps(str(model.resolve())))
            .replace("__OUTPUT_PATH__", json.dumps(str(output.resolve())))
            .replace("__SCALE_FACTOR__", repr(float(scale))))


def _validate_mesh_archive(path: Path) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError("Blender reported success but did not create mesh data.")
    try:
        with np.load(path, allow_pickle=False) as archive:
            if not {"points", "normals"}.issubset(archive.files):
                raise ValueError("NPZ must contain points and normals arrays.")
            points = np.asarray(archive["points"])
            normals = np.asarray(archive["normals"])
    except (OSError, ValueError, EOFError, zipfile.BadZipFile) as exc:
        raise RuntimeError(f"Blender output is not a valid mesh NPZ: {exc}") from exc
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise RuntimeError("Blender output points must be a non-empty Nx3 array.")
    if normals.shape != points.shape:
        raise RuntimeError("Blender output normals must match the points array shape.")
    if not np.isfinite(points).all() or not np.isfinite(normals).all():
        raise RuntimeError("Blender output contains non-finite coordinates or normals.")
    return {"vertex_count": int(len(points)), "npz_path": str(path)}


def extract_mesh(blender_executable: str | Path, model_path: str | Path,
                 output_npz: str | Path, scale: float = 1.0,
                 timeout: int = 600) -> dict:
    blender, model, output = Path(blender_executable), Path(model_path), Path(output_npz)
    if not blender.is_file():
        raise FileNotFoundError(f"Blender executable not found: {blender}")
    if not model.is_file():
        raise FileNotFoundError(f"Input model not found: {model}")
    if model.suffix.lower() not in {".obj", ".fbx"}:
        raise ValueError("Input must be OBJ or FBX.")
    if not math.isfinite(float(scale)) or scale <= 0:
        raise ValueError("Scale must be a finite positive number.")
    if not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
        raise ValueError("Timeout must be positive.")
    output.parent.mkdir(parents=True, exist_ok=True)
    # Never accept a stale NPZ left by an earlier run as this run's output.
    output.unlink(missing_ok=True)
    Path(str(output) + ".meta.json").unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="gpt_pipeline_arma_") as temp:
        script = Path(temp) / "extract_mesh.py"
        script.write_text(_make_script(model, output, scale), encoding="utf-8")
        command = [str(blender), "--background", "--factory-startup", "--python", str(script)]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            partial = exc.stderr or exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            raise TimeoutError(
                f"Blender exceeded the {timeout}-second timeout. {str(partial)[-3000:]}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not start Blender: {exc}") from exc

    if result.returncode:
        details = (result.stderr or result.stdout or "No Blender diagnostics")[-6000:]
        raise RuntimeError(f"Blender failed (exit {result.returncode}):\n{details}")
    try:
        validation = _validate_mesh_archive(output)
    except RuntimeError as exc:
        details = (result.stderr or "") + "\\n" + (result.stdout or "")
        details = details[-8000:] if details.strip() else "Blender returned no diagnostic output."
        raise RuntimeError(f"{exc}\\nBlender diagnostics:\\n{details}") from exc
    return {**validation, "stdout": (result.stdout or "")[-3000:]}
