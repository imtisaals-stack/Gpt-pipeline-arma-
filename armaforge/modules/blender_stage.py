from __future__ import annotations

import array
import json
import math
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import numpy as np


BLENDER_SCRIPT = r'''
import bpy
import array
import json
import struct
import sys
import traceback

model_path = __MODEL_PATH__
output_path = __OUTPUT_PATH__
scale_factor = __SCALE_FACTOR__

def _armaforge_exception_hook(exc_type, exc_value, exc_tb):
    try:
        with open(output_path + ".error.txt", "w") as diagnostic:
            traceback.print_exception(exc_type, exc_value, exc_tb, file=diagnostic)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _armaforge_exception_hook

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

extension = model_path.rsplit(".", 1)[-1].lower()
if bpy.app.version < (2, 80, 0):
    # Blender 2.79 ships OBJ/FBX importers as legacy add-ons. Do not use
    # hasattr(bpy.ops, ...) here: Blender's dynamic operator proxy can report
    # an operator as present even when it is not registered.
    if extension == "obj":
        bpy.ops.wm.addon_enable(module="io_scene_obj")
        bpy.ops.import_scene.obj(filepath=model_path)
    elif extension == "fbx":
        bpy.ops.wm.addon_enable(module="io_scene_fbx")
        bpy.ops.import_scene.fbx(filepath=model_path)
    else:
        raise RuntimeError("Only OBJ and FBX inputs are supported.")
else:
    if extension == "obj":
        # Blender 2.80+ uses the legacy import_scene operator until the
        # newer wm.obj_import operator is available.
        try:
            bpy.ops.wm.obj_import(filepath=model_path)
        except Exception:
            bpy.ops.import_scene.obj(filepath=model_path)
    elif extension == "fbx":
        bpy.ops.import_scene.fbx(filepath=model_path)
    else:
        raise RuntimeError("Only OBJ and FBX inputs are supported.")

objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not objects:
    raise RuntimeError("No mesh objects found after import.")

points, normals = array.array("f"), array.array("f")
scene = bpy.context.scene

# Blender 2.79 has no evaluated dependency graph API. Use Object.to_mesh()
# with the scene argument there; retain evaluated meshes for Blender 2.80+.
if bpy.app.version < (2, 80, 0):
    for obj in objects:
        mesh = obj.to_mesh(scene, True, 'PREVIEW')
        try:
            world = obj.matrix_world.copy()
            normal_matrix = world.to_3x3().inverted().transposed()
            for vertex in mesh.vertices:
                co = world * vertex.co
                normal = (normal_matrix * vertex.normal).normalized()
                points.extend((co.x * scale_factor, co.y * scale_factor, co.z * scale_factor))
                normals.extend((normal.x, normal.y, normal.z))
        finally:
            if mesh is not None:
                bpy.data.meshes.remove(mesh)
else:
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
                points.extend((co.x * scale_factor, co.y * scale_factor, co.z * scale_factor))
                normals.extend((normal.x, normal.y, normal.z))
        finally:
            evaluated.to_mesh_clear()

if not points:
    raise RuntimeError("No vertices extracted.")
if points.itemsize != 4 or normals.itemsize != 4:
    raise RuntimeError("Unsupported platform float size; expected 32-bit floats.")
if sys.byteorder != "little":
    points.byteswap()
    normals.byteswap()

with open(output_path, "wb") as handle:
    handle.write(struct.pack("<I", len(points) // 3))
    points.tofile(handle)
    normals.tofile(handle)

with open(output_path + ".meta.json", "w", encoding="utf-8") as handle:
    json.dump({"mesh_objects": len(objects), "vertex_count": len(points) // 3,
               "blender_version": bpy.app.version_string}, handle, indent=2)
'''


def _make_script(model: Path, output: Path, scale: float) -> str:
    return (BLENDER_SCRIPT
            .replace("__MODEL_PATH__", json.dumps(str(model.resolve())))
            .replace("__OUTPUT_PATH__", json.dumps(str(output.resolve())))
            .replace("__SCALE_FACTOR__", repr(float(scale))))


def _convert_blender_raw(raw_path: Path, output_npz: Path, metadata_path: Path) -> dict:
    if not raw_path.is_file() or raw_path.stat().st_size < 4:
        raise RuntimeError("Blender reported success but did not create mesh data.")
    try:
        with raw_path.open("rb") as handle:
            header = handle.read(4)
            vertex_count = struct.unpack("<I", header)[0]
            if vertex_count == 0:
                raise ValueError("Blender output contains zero vertices.")
            expected_bytes = 4 + vertex_count * 6 * 4
            actual_bytes = raw_path.stat().st_size
            if actual_bytes != expected_bytes:
                raise ValueError(
                    f"Raw mesh data is truncated or malformed: expected {expected_bytes} "
                    f"bytes, found {actual_bytes}."
                )
            values = np.fromfile(handle, dtype="<f4")
        expected_values = vertex_count * 6
        if values.size != expected_values:
            raise ValueError(
                f"Raw mesh data is truncated or malformed: expected {expected_values} "
                f"float values, found {values.size}."
            )
        points = values[:vertex_count * 3].reshape(vertex_count, 3)
        normals = values[vertex_count * 3:].reshape(vertex_count, 3)
        if not np.isfinite(points).all() or not np.isfinite(normals).all():
            raise ValueError("Blender output contains non-finite coordinates or normals.")
        metadata = {}
        if metadata_path.is_file():
            loaded = json.loads(metadata_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                metadata = loaded
        np.savez_compressed(output_npz, points=points, normals=normals)
        final_metadata = {**metadata, "vertex_count": int(vertex_count),
                          "npz_path": str(output_npz)}
        Path(str(output_npz) + ".meta.json").write_text(
            json.dumps(final_metadata, indent=2), encoding="utf-8")
        return final_metadata
    except (OSError, ValueError, EOFError, struct.error) as exc:
        raise RuntimeError(f"Blender raw mesh output is invalid: {exc}") from exc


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
                 timeout: int = 600, log=None) -> dict:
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
    raw_output = output.with_suffix(".meshraw")
    raw_metadata = Path(str(raw_output) + ".meta.json")
    raw_error = Path(str(raw_output) + ".error.txt")
    output.unlink(missing_ok=True)
    Path(str(output) + ".meta.json").unlink(missing_ok=True)
    raw_output.unlink(missing_ok=True)
    raw_metadata.unlink(missing_ok=True)
    raw_error.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="gpt_pipeline_arma_") as temp:
        script = Path(temp) / "extract_mesh.py"
        script.write_text(_make_script(model, raw_output, scale), encoding="utf-8")
        command = [str(blender), "--background", "--factory-startup", "-noaudio", "--python-exit-code", "1", "--python", str(script)]
        if log:
            log(f"Starting Blender to import source model: {model.name}")
        run_options = {"capture_output": True, "text": True,
                       "timeout": timeout, "check": False}
        if sys.platform == "win32":
            run_options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            result = subprocess.run(command, **run_options)
        except subprocess.TimeoutExpired as exc:
            partial = exc.stderr or exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            raise TimeoutError(
                f"Blender exceeded the {timeout}-second timeout. {str(partial)[-3000:]}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not start Blender: {exc}") from exc

    if log:
        log("Blender source import process finished; validating extracted mesh data.")
    if result.returncode:
        # Blender 2.79 writes some startup warnings to stderr and Python
        # tracebacks to stdout. Keep both streams; selecting stderr first
        # can hide the actual exception and make failures un-debuggable.
        details = ((result.stdout or "") + "\n" + (result.stderr or "")).strip()
        if raw_error.is_file():
            details += "\nBlender Python traceback:\n" + raw_error.read_text(encoding="utf-8", errors="replace")
        details = details[-12000:] if details else "No Blender diagnostics"
        raise RuntimeError(f"Blender failed (exit {result.returncode}):\n{details}")
    try:
        metadata = _convert_blender_raw(raw_output, output, raw_metadata)
        validation = _validate_mesh_archive(output)
    except RuntimeError as exc:
        details = (result.stderr or "") + "\n" + (result.stdout or "")
        details = details[-8000:] if details.strip() else "Blender returned no diagnostic output."
        raise RuntimeError(f"{exc}\nBlender diagnostics:\n{details}") from exc
    finally:
        raw_output.unlink(missing_ok=True)
        raw_metadata.unlink(missing_ok=True)
    return {**validation, "metadata": metadata, "stdout": (result.stdout or "")[-3000:]}
