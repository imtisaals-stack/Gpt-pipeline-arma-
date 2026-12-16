from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path


BLENDER_SCRIPT = r'''
import bpy
import json
import numpy as np

model_path = MODEL_PATH
output_path = OUTPUT_PATH
scale_factor = SCALE_FACTOR

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

extension = model_path.rsplit(".", 1)[-1].lower()
if extension == "obj":
    if hasattr(bpy.ops.wm, "obj_import"):
        bpy.ops.wm.obj_import(filepath=model_path)
    else:
        bpy.ops.import_scene.obj(filepath=model_path)
elif extension == "fbx":
    bpy.ops.import_scene.fbx(filepath=model_path)
else:
    raise RuntimeError("Only OBJ and FBX inputs are supported.")

objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not objects:
    raise RuntimeError("No mesh objects found after import.")

points, normals = [], []
for obj in objects:
    depsgraph = bpy.context.evaluated_depsgraph_get()
    evaluated = obj.evaluated_get(depsgraph)
    mesh = evaluated.to_mesh()
    try:
        world = evaluated.matrix_world.copy()
        for vertex in mesh.vertices:
            co = world @ vertex.co
            normal = (world.to_3x3() @ vertex.normal).normalized()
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
    json.dump({"mesh_objects": len(objects), "vertex_count": len(points)}, handle, indent=2)
'''


def _make_script(model: Path, output: Path, scale: float) -> str:
    return (BLENDER_SCRIPT
            .replace("MODEL_PATH", json.dumps(str(model.resolve())))
            .replace("OUTPUT_PATH", json.dumps(str(output.resolve())))
            .replace("SCALE_FACTOR", repr(float(scale))))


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
    if scale <= 0:
        raise ValueError("Scale must be positive.")
    output.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="gpt_pipeline_arma_") as temp:
        script = Path(temp) / "extract_mesh.py"
        script.write_text(_make_script(model, output, scale), encoding="utf-8")
        command = [str(blender), "--background", "--factory-startup", "--python", str(script)]
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout, check=False)
    if result.returncode:
        details = (result.stderr or result.stdout or "No Blender diagnostics")[-6000:]
        raise RuntimeError(f"Blender failed (exit {result.returncode}):\n{details}")
    if not output.is_file():
        raise RuntimeError("Blender reported success but did not create mesh data.")
    return {"npz_path": str(output), "stdout": result.stdout[-3000:]}
