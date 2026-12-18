from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path

from armaforge.modules.segmentation import build_coordinate_frame


LEGACY_EXPORT_SCRIPT = r'''
import bpy
import bmesh
import json
import os
import subprocess
import sys
import traceback
from mathutils import Matrix, Vector

model_path = __MODEL_PATH__
output_path = __OUTPUT_PATH__
addon_zip = __ADDON_ZIP__
o2script_path = __O2SCRIPT_PATH__
scale_factor = __SCALE_FACTOR__
basis_values = __BASIS_MATRIX__
geometry_mass = __GEOMETRY_MASS__
error_path = output_path + ".error.txt"

def _exception_hook(exc_type, exc_value, exc_tb):
    try:
        with open(error_path, "w") as handle:
            traceback.print_exception(exc_type, exc_value, exc_tb, file=handle)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _exception_hook

if bpy.app.version < (2, 70, 0) or bpy.app.version >= (2, 80, 0):
    raise RuntimeError("Legacy ArmAToolbox exporter requires Blender 2.7x; detected " + bpy.app.version_string)
if not os.path.isfile(addon_zip):
    raise RuntimeError("ArmAToolbox Blender 2.7x ZIP was not found: " + addon_zip)
if not os.path.isfile(o2script_path):
    raise RuntimeError("O2Script.exe was not found: " + o2script_path)

install_result = bpy.ops.wm.addon_install(filepath=addon_zip, overwrite=True)
if 'FINISHED' not in install_result:
    raise RuntimeError("Could not install ArmAToolbox add-on: " + str(install_result))
enable_result = bpy.ops.wm.addon_enable(module="ArmaToolbox")
if 'FINISHED' not in enable_result:
    raise RuntimeError("Could not enable ArmAToolbox add-on: " + str(enable_result))
import ArmaToolbox

# ArmAToolbox's upstream operator ignores subprocess.call's return code.
# Wrap that exact call so a failed O2Script process cannot be reported as success.
o2script_returncodes = []
def _checked_o2script_call(command, shell=True):
    returncode = subprocess.call(command, shell=shell)
    o2script_returncodes.append(returncode)
    if returncode != 0:
        raise RuntimeError("O2Script.exe returned exit code " + str(returncode))
    return returncode

ArmaToolbox.call = _checked_o2script_call

addon_entry = bpy.context.user_preferences.addons.get("ArmaToolbox")
if addon_entry is None:
    raise RuntimeError("ArmAToolbox preferences are not registered.")
addon_entry.preferences.o2ScriptProp = os.path.abspath(o2script_path)

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
extension = os.path.splitext(model_path)[1].lower()
if extension == ".obj":
    bpy.ops.wm.addon_enable(module="io_scene_obj")
    bpy.ops.import_scene.obj(filepath=model_path)
elif extension == ".fbx":
    bpy.ops.wm.addon_enable(module="io_scene_fbx")
    bpy.ops.import_scene.fbx(filepath=model_path)
else:
    raise RuntimeError("Only OBJ and FBX input models are supported.")

mesh_objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not mesh_objects:
    raise RuntimeError("No mesh objects were imported.")
bpy.ops.object.select_all(action="DESELECT")
for obj in mesh_objects:
    obj.select = True
bpy.context.scene.objects.active = mesh_objects[0]
if len(mesh_objects) > 1:
    bpy.ops.object.join()
visual = bpy.context.scene.objects.active
visual.name = "VisualLOD"
visual.data.name = "VisualLODMesh"
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

basis = Matrix(basis_values).transposed()
for vertex in visual.data.vertices:
    vertex.co = (basis * vertex.co) * scale_factor
visual.data.update()

visual_props = visual.armaObjProps
visual_props.isArmaObject = True
visual_props.lod = "-1.0"
visual_props.lodDistance = 1.0

# Generate a conservative Geometry LOD from the visual mesh's convex hull.
geometry = visual.copy()
geometry.data = visual.data.copy()
geometry.name = "GeometryLOD"
geometry.data.name = "GeometryLODMesh"
bpy.context.scene.objects.link(geometry)
bpy.ops.object.select_all(action="DESELECT")
geometry.select = True
bpy.context.scene.objects.active = geometry
bpy.ops.object.mode_set(mode="EDIT")
bpy.ops.mesh.select_all(action="SELECT")
bpy.ops.mesh.convex_hull()
bpy.ops.mesh.quads_convert_to_tris()
bpy.ops.object.mode_set(mode="OBJECT")
if len(geometry.data.vertices) < 4 or len(geometry.data.polygons) < 4:
    raise RuntimeError("Generated Geometry LOD is degenerate; at least four non-coplanar vertices are required.")
geometry_props = geometry.armaObjProps
geometry_props.isArmaObject = True
geometry_props.lod = "1.000e+13"
geometry_props.mass = float(geometry_mass)
component = geometry.vertex_groups.new("Component01")
component.add([vertex.index for vertex in geometry.data.vertices], 1.0, "REPLACE")

# ArmAToolbox 2.7x stores per-vertex mass in the FHQWeights BMesh layer.
bm = bmesh.new()
try:
    bm.from_mesh(geometry.data)
    mass_layer = bm.verts.layers.float.get("FHQWeights")
    if mass_layer is None:
        mass_layer = bm.verts.layers.float.new("FHQWeights")
    mass_per_vertex = float(geometry_mass) / max(1, len(bm.verts))
    for vertex in bm.verts:
        vertex[mass_layer] = mass_per_vertex
    bm.to_mesh(geometry.data)
    geometry.data.update()
finally:
    bm.free()

bpy.ops.object.select_all(action="DESELECT")
visual.select = True
geometry.select = True
bpy.context.scene.objects.active = visual

export_operator = getattr(bpy.ops.armatoolbox, "export", None)
if export_operator is None:
    raise RuntimeError("ArmAToolbox export operator armatoolbox.export is not registered.")
export_result = export_operator(filepath=output_path, selectionOnly=False)
if 'FINISHED' not in export_result:
    raise RuntimeError("ArmAToolbox P3D export operator did not finish: " + str(export_result))
if not o2script_returncodes:
    raise RuntimeError("ArmAToolbox export completed without invoking O2Script.exe.")
if o2script_returncodes[-1] != 0:
    raise RuntimeError("O2Script.exe failed with exit code " + str(o2script_returncodes[-1]))

if not os.path.isfile(output_path) or os.path.getsize(output_path) < 8:
    raise RuntimeError("ArmAToolbox did not create a non-empty P3D output.")
with open(output_path, "rb") as handle:
    signature = handle.read(4)
if signature != b"MLOD":
    raise RuntimeError("ArmAToolbox output does not have an editable MLOD signature.")

with open(output_path + ".meta.json", "w") as handle:
    json.dump({
        "format": "MLOD",
        "round_trip_validated": False,
        "exporter": "ArmAToolbox blender27x",
        "exporter_version": list(ArmaToolbox.bl_info.get("version", ())),
        "blender_version": bpy.app.version_string,
        "o2script": o2script_path,
        "lods_written": ["Visual", "Geometry"],
        "visual_vertex_count": len(visual.data.vertices),
        "visual_polygon_count": len(visual.data.polygons),
        "geometry_vertex_count": len(geometry.data.vertices),
        "geometry_polygon_count": len(geometry.data.polygons),
        "geometry_component_selection": "Component01",
        "geometry_total_mass_kg": float(geometry_mass),
        "limitations": [
            "Legacy route currently creates Visual and convex-hull Geometry LODs only.",
            "Reference LOD copying, generated Fire/Memory/Shadow LODs and material remapping are not yet supported by this legacy adapter.",
            "The generated MLOD has not been independently re-imported for round-trip verification."
        ]
    }, handle, indent=2)
'''


def _script(model: Path, output: Path, addon_zip: Path, o2script: Path,
            basis: list[list[float]], scale: float, geometry_mass: float) -> str:
    return (LEGACY_EXPORT_SCRIPT
            .replace("__MODEL_PATH__", json.dumps(str(model.resolve())))
            .replace("__OUTPUT_PATH__", json.dumps(str(output.resolve())))
            .replace("__ADDON_ZIP__", json.dumps(str(addon_zip.resolve())))
            .replace("__O2SCRIPT_PATH__", json.dumps(str(o2script.resolve())))
            .replace("__BASIS_MATRIX__", json.dumps(basis))
            .replace("__SCALE_FACTOR__", repr(float(scale)))
            .replace("__GEOMETRY_MASS__", repr(float(geometry_mass))))


def export_legacy_p3d(blender_executable: str | Path, model_path: str | Path,
                      output_p3d: str | Path, armatoolbox_zip: str | Path,
                      o2script_executable: str | Path, scale: float = 1.0,
                      forward_axis: str = "+Y", up_axis: str = "+Z",
                      geometry_total_mass: float = 1.0, timeout: int = 600) -> dict:
    blender, model, output, addon, o2script = map(
        Path, (blender_executable, model_path, output_p3d, armatoolbox_zip, o2script_executable)
    )
    for label, path in (("Blender executable", blender), ("Input model", model),
                        ("ArmAToolbox Blender 2.7x ZIP", addon), ("O2Script.exe", o2script)):
        if not path.is_file():
            raise FileNotFoundError("%s not found: %s" % (label, path))
    if model.suffix.lower() not in {".obj", ".fbx"}:
        raise ValueError("Input model must be OBJ or FBX.")
    if addon.suffix.lower() != ".zip":
        raise ValueError("ArmAToolbox must be supplied as its Blender 2.7x add-on ZIP.")
    if o2script.suffix.lower() != ".exe":
        raise ValueError("O2Script path must point to O2Script.exe.")
    if not math.isfinite(float(scale)) or scale <= 0:
        raise ValueError("Scale must be a finite positive number.")
    if not math.isfinite(float(geometry_total_mass)) or geometry_total_mass < 0.001:
        raise ValueError("Geometry LOD mass must be finite and at least 0.001 kg.")
    if not math.isfinite(float(timeout)) or timeout <= 0:
        raise ValueError("Export timeout must be finite and positive.")

    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = Path(str(output) + ".meta.json")
    error_path = Path(str(output) + ".error.txt")
    output.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)
    error_path.unlink(missing_ok=True)
    basis = build_coordinate_frame(forward_axis, up_axis).tolist()

    with tempfile.TemporaryDirectory(prefix="armaforge_legacy_p3d_") as temp:
        script_path = Path(temp) / "export_legacy_p3d.py"
        script_path.write_text(_script(model, output, addon, o2script, basis, scale, geometry_total_mass),
                               encoding="utf-8")
        command = [str(blender), "--background", "--factory-startup", "-noaudio",
                   "--python-exit-code", "1", "--python", str(script_path)]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError("Blender legacy P3D export exceeded %s seconds." % timeout) from exc
        except OSError as exc:
            raise RuntimeError("Could not start Blender for legacy P3D export: %s" % exc) from exc

    diagnostics = ((result.stderr or "") + "\n" + (result.stdout or ""))[-12000:]
    if result.returncode:
        detail = error_path.read_text(encoding="utf-8", errors="replace") if error_path.is_file() else diagnostics
        raise RuntimeError("Legacy ArmAToolbox P3D export failed (exit %s):\n%s" % (result.returncode, detail[-12000:]))
    if not output.is_file() or output.stat().st_size < 8 or output.read_bytes()[:4] != b"MLOD":
        raise RuntimeError("Legacy exporter returned success but did not create a valid MLOD signature.\n" + diagnostics)
    if not metadata_path.is_file():
        raise RuntimeError("Legacy exporter created an MLOD but omitted its metadata.")
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    if metadata.get("format") != "MLOD" or metadata.get("exporter") != "ArmAToolbox blender27x":
        raise RuntimeError("Legacy exporter metadata does not identify the expected MLOD exporter.")
    return {"status": "exported_with_limitations", "format": "MLOD",
            "p3d_path": str(output), "metadata_path": str(metadata_path),
            "lod_count": len(metadata.get("lods_written", [])), "metadata": metadata,
            "stdout": (result.stdout or "")[-3000:]}
