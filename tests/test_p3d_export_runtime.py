"""Real P3D exporter test. Requires Blender and the Arma 3 Object Builder add-on ZIP."""
import json
import os
import subprocess
from pathlib import Path

import pytest


BLENDER = os.environ.get("BLENDER_EXECUTABLE")
ADDON_ZIP = os.environ.get("A3OB_ADDON_ZIP")
pytestmark = pytest.mark.skipif(
    not BLENDER or not ADDON_ZIP,
    reason="BLENDER_EXECUTABLE and A3OB_ADDON_ZIP are required",
)


def test_addon_exports_and_reimports_minimal_mlod_p3d(tmp_path):
    output = tmp_path / "triangle.p3d"
    script = tmp_path / "export_triangle.py"
    script.write_text(
        "import bpy\\n"
        f"addon_zip = {json.dumps(str(Path(ADDON_ZIP).resolve()))}\\n"
        f"output_path = {json.dumps(str(output.resolve()))}\\n"
        "install_result = bpy.ops.preferences.addon_install(filepath=addon_zip, overwrite=True)\\n"
        "if 'FINISHED' not in install_result:\\n"
        "    raise RuntimeError('Could not install Arma 3 Object Builder add-on: ' + str(install_result))\\n"
        "enable_result = bpy.ops.preferences.addon_enable(module='Arma3ObjectBuilder')\\n"
        "if 'FINISHED' not in enable_result:\\n"
        "    raise RuntimeError('Could not enable Arma 3 Object Builder add-on: ' + str(enable_result))\\n"
        "mesh = bpy.data.meshes.new('TriangleMesh')\\n"
        "mesh.from_pydata([(0, 0, 0), (1, 0, 0), (0, 1, 0)], [], [(0, 1, 2)])\\n"
        "mesh.update()\\n"
        "obj = bpy.data.objects.new('VisualLOD', mesh)\\n"
        "bpy.context.collection.objects.link(obj)\\n"
        "obj.a3ob_properties_object.is_a3_lod = True\\n"
        "obj.a3ob_properties_object.lod = '0'\\n"
        "obj.a3ob_properties_object.resolution = 1\\n"
        "export_result = bpy.ops.a3ob.export_p3d(filepath=output_path, validate_meshes=True, apply_transforms=True, sort_sections=True, generate_components=True)\\n"
        "if 'FINISHED' not in export_result:\\n"
        "    raise RuntimeError('P3D export operator did not finish: ' + str(export_result))\\n"
        "with open(output_path, 'rb') as handle:\\n"
        "    signature = handle.read(4)\\n"
        "if signature != b'MLOD':\\n"
        "    raise RuntimeError('Unexpected P3D signature: ' + repr(signature))\\n"
        "bpy.ops.object.select_all(action='SELECT')\\n"
        "bpy.ops.object.delete(use_global=False)\\n"
        "import_result = bpy.ops.a3ob.import_p3d(filepath=output_path)\\n"
        "if 'FINISHED' not in import_result:\\n"
        "    raise RuntimeError('P3D re-import operator did not finish: ' + str(import_result))\\n"
        "lods = [item for item in bpy.context.scene.objects if item.type == 'MESH' and item.a3ob_properties_object.is_a3_lod]\\n"
        "if not lods:\\n"
        "    raise RuntimeError('P3D re-import did not restore a LOD mesh.')\\n"
        "print('P3D round-trip OK; LOD count:', len(lods))\\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        [str(BLENDER), "--background", "--factory-startup", "--python", str(script)],
        capture_output=True, text=True, timeout=240, check=False,
    )
    diagnostics = (result.stderr or "") + "\\n" + (result.stdout or "")
    assert result.returncode == 0, diagnostics[-10000:]
    assert output.is_file(), diagnostics[-10000:]
    assert output.read_bytes()[:4] == b"MLOD"
    assert "P3D round-trip OK" in diagnostics
