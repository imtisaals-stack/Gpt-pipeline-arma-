from __future__ import annotations

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path


_REFERENCE_PARSE_SCRIPT = r'''
import bpy
import json
import sys
import traceback

addon_zip = __ADDON_ZIP__
reference_path = __REFERENCE_PATH__
error_path = __ERROR_PATH__

def _armaforge_reference_exception_hook(exc_type, exc_value, exc_tb):
    try:
        with open(error_path, "w") as diagnostic:
            traceback.print_exception(exc_type, exc_value, exc_tb, file=diagnostic)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _armaforge_reference_exception_hook

# Blender 2.79b uses the legacy ArmAToolbox add-on. Modern A3OB
# cannot be loaded in this runtime; use the legacy import operator instead.
legacy_blender = bpy.app.version < (2, 80, 0)
if legacy_blender:
    install_result = bpy.ops.wm.addon_install(filepath=addon_zip, overwrite=True)
    if 'FINISHED' not in install_result:
        raise RuntimeError("Could not install legacy ArmAToolbox add-on: " + str(install_result))
    enable_result = bpy.ops.wm.addon_enable(module="ArmaToolbox")
    if 'FINISHED' not in enable_result:
        raise RuntimeError("Could not enable legacy ArmAToolbox add-on: " + str(enable_result))
    import ArmaToolbox
    # "import" is a Python keyword; resolve the legacy operator dynamically.
    legacy_import = getattr(bpy.ops.armatoolbox, "import", None)
    if legacy_import is None:
        raise RuntimeError("ArmAToolbox import operator is not registered.")
    import_result = legacy_import(filepath=reference_path, layeredLods=False)
    if 'FINISHED' not in import_result:
        raise RuntimeError("ArmAToolbox MLOD import did not finish: " + str(import_result))
    lods = []
    all_points = []
    visual_points = []
    visual_origin = None
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or not getattr(obj, "armaObjProps", None):
            continue
        props = obj.armaObjProps
        if not getattr(props, "isArmaObject", False):
            continue
        lod_value = str(props.lod)
        resolution = float(props.lodDistance if lod_value == "-1.0" else props.lod)
        points = [obj.matrix_world * vertex.co for vertex in obj.data.vertices]
        if points:
            minimum = [min(float(point[i]) for point in points) for i in range(3)]
            maximum = [max(float(point[i]) for point in points) for i in range(3)]
            all_points.extend(points)
            if lod_value in {"-1.0", "0.0", "0"}:
                visual_points.extend(points)
                if visual_origin is None:
                    visual_origin = [float(value) for value in obj.matrix_world.translation]
        else:
            minimum, maximum = None, None
        lods.append({
            "lod": lod_value,
            "resolution": resolution,
            "vertex_count": len(obj.data.vertices),
            "polygon_count": len(obj.data.polygons),
            "selection_names": sorted(group.name for group in obj.vertex_groups),
            "bounds_min": minimum,
            "bounds_max": maximum,
        })
    exporter_version = list(ArmaToolbox.bl_info.get("version", ()))
else:
    preferences_ops = getattr(bpy.ops, "preferences", None)
    install_operator = getattr(preferences_ops, "addon_install", None) if preferences_ops else None
    if install_operator is None:
        install_operator = bpy.ops.wm.addon_install
    install_result = install_operator(filepath=addon_zip, overwrite=True)
    if 'FINISHED' not in install_result:
        raise RuntimeError("Could not install Arma 3 Object Builder add-on: " + str(install_result))
    enable_operator = getattr(preferences_ops, "addon_enable", None) if preferences_ops else None
    if enable_operator is None:
        enable_operator = bpy.ops.wm.addon_enable
    enable_result = enable_operator(module="Arma3ObjectBuilder")
    if 'FINISHED' not in enable_result:
        raise RuntimeError("Could not enable Arma 3 Object Builder add-on: " + str(enable_result))
    import Arma3ObjectBuilder
    result = bpy.ops.a3ob.import_p3d(filepath=reference_path)
    if 'FINISHED' not in result:
        raise RuntimeError("MLOD import operator did not finish: " + str(result))
    lods = []
    all_points = []
    visual_points = []
    visual_origin = None
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH" or not obj.a3ob_properties_object.is_a3_lod:
            continue
        props = obj.a3ob_properties_object
        points = [obj.matrix_world @ vertex.co for vertex in obj.data.vertices]
        if points:
            minimum = [min(float(point[i]) for point in points) for i in range(3)]
            maximum = [max(float(point[i]) for point in points) for i in range(3)]
            all_points.extend(points)
            if str(props.lod) == "0":
                visual_points.extend(points)
                if visual_origin is None:
                    visual_origin = [float(value) for value in obj.matrix_world.translation]
        else:
            minimum, maximum = None, None
        lods.append({
            "lod": str(props.lod),
            "resolution": float(props.resolution),
            "vertex_count": len(obj.data.vertices),
            "polygon_count": len(obj.data.polygons),
            "selection_names": sorted(group.name for group in obj.vertex_groups),
            "bounds_min": minimum,
            "bounds_max": maximum,
        })
    exporter_version = list(Arma3ObjectBuilder.bl_info["version"])


if not lods:
    raise RuntimeError("The supplied P3D contains no importable MLOD LOD objects.")
if not all_points:
    raise RuntimeError("The supplied MLOD contains no geometry vertices to measure.")

measurement_points = visual_points if visual_points else all_points
bounds_min = [min(float(point[i]) for point in measurement_points) for i in range(3)]
bounds_max = [max(float(point[i]) for point in measurement_points) for i in range(3)]
dimensions = [bounds_max[i] - bounds_min[i] for i in range(3)]
if any(value <= 1e-9 for value in dimensions):
    raise RuntimeError("Reference MLOD has a zero or near-zero overall dimension.")
center = [(bounds_min[i] + bounds_max[i]) / 2.0 for i in range(3)]

with open(__OUTPUT_JSON__, "w", encoding="utf-8") as handle:
    json.dump({
        "format": "MLOD",
        "reference_path": reference_path,
        "dimensions": dimensions,
        "bounds_min": bounds_min,
        "bounds_max": bounds_max,
        "bounds_center": center,
        "origin": visual_origin if visual_origin is not None else [0.0, 0.0, 0.0],
        "lod_count": len(lods),
        "lods": sorted(lods, key=lambda item: (item["lod"], item["resolution"])),
        "blender_version": bpy.app.version_string,
        "exporter_version": exporter_version,
    }, handle, indent=2)
'''


def inspect_reference_mlod(blender_executable: str | Path,
                            reference_p3d: str | Path,
                            addon_zip: str | Path,
                            timeout: int = 300, log=None) -> dict:
    """Import an editable MLOD with Object Builder and extract reusable template metadata."""
    blender, reference, addon = map(Path, (blender_executable, reference_p3d, addon_zip))
    if not blender.is_file():
        raise FileNotFoundError(f"Blender executable not found: {blender}")
    if not reference.is_file():
        raise FileNotFoundError(f"Reference P3D file not found: {reference}")
    if reference.suffix.lower() != ".p3d":
        raise ValueError("Reference template must be a .p3d file.")
    if reference.stat().st_size < 8 or reference.read_bytes()[:4] != b"MLOD":
        raise ValueError("Reference P3D must be an editable MLOD file; ODOL is not supported.")
    if not addon.is_file() or addon.suffix.lower() != ".zip":
        raise FileNotFoundError(f"Arma 3 Object Builder add-on ZIP not found: {addon}")
    if not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
        raise ValueError("Reference inspection timeout must be a finite positive number.")

    with tempfile.TemporaryDirectory(prefix="gpt_pipeline_reference_") as temp:
        output_json = Path(temp) / "reference_template.json"
        error_log = Path(temp) / "reference_inspection_error.txt"
        script_path = Path(temp) / "inspect_reference.py"
        script = (_REFERENCE_PARSE_SCRIPT
                  .replace("__ADDON_ZIP__", json.dumps(str(addon.resolve())))
                  .replace("__REFERENCE_PATH__", json.dumps(str(reference.resolve())))
                  .replace("__OUTPUT_JSON__", json.dumps(str(output_json.resolve())))
                  .replace("__ERROR_PATH__", json.dumps(str(error_log.resolve()))))
        script_path.write_text(script, encoding="utf-8")
        command = [str(blender), "--background", "--factory-startup", "-noaudio",
                   "--python-exit-code", "1", "--python", str(script_path)]
        if log:
            log(f"Starting Blender to inspect reference MLOD: {reference.name}")
        if log:
            log(f"Launching Blender 2.79/compatible runtime for reference P3D: {reference.name}")
        run_options = {"capture_output": True, "text": True,
                       "timeout": timeout, "check": False}
        if sys.platform == "win32":
            run_options["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            completed = subprocess.run(command, **run_options)
        except subprocess.TimeoutExpired as exc:
            partial = exc.stderr or exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            raise TimeoutError(
                f"Reference MLOD inspection exceeded {timeout} seconds. "
                f"Blender output before timeout: {str(partial)[-4000:]}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not start Blender for reference inspection: {exc}") from exc
        diagnostics = ((completed.stderr or "") + "\n" + (completed.stdout or ""))
        if error_log.is_file():
            diagnostics += "\nBlender Python traceback:\n" + error_log.read_text(
                encoding="utf-8", errors="replace")
        diagnostics = diagnostics[-12000:]
        if completed.returncode:
            raise RuntimeError(f"Reference MLOD inspection failed (exit {completed.returncode}):\n{diagnostics}")
        if not output_json.is_file():
            raise RuntimeError("Reference MLOD inspection produced no metadata file.\n" + diagnostics)
        try:
            metadata = json.loads(output_json.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Reference MLOD metadata is invalid: {exc}") from exc

    if metadata.get("format") != "MLOD" or not isinstance(metadata.get("lods"), list):
        raise RuntimeError("Reference parser returned an invalid MLOD metadata structure.")
    dimensions = metadata.get("dimensions")
    if (not isinstance(dimensions, list) or len(dimensions) != 3
            or any(not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0
                   for value in dimensions)):
        raise RuntimeError("Reference parser returned invalid model dimensions.")
    return metadata
