"""Real Blender integration tests. Set BLENDER_EXECUTABLE to a Blender binary."""
import json
import os
import subprocess
from pathlib import Path

import numpy as np
import pytest

from armaforge.modules.blender_stage import extract_mesh


BLENDER = os.environ.get("BLENDER_EXECUTABLE")
pytestmark = pytest.mark.skipif(not BLENDER, reason="BLENDER_EXECUTABLE is not configured")


def test_real_blender_imports_obj_and_exports_valid_mesh(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_triangle.obj"
    result = extract_mesh(BLENDER, fixture, tmp_path / "triangle.npz", timeout=180)
    with np.load(result["npz_path"], allow_pickle=False) as archive:
        points = archive["points"]
        normals = archive["normals"]
    assert points.shape == (3, 3)
    assert normals.shape == (3, 3)
    assert np.isfinite(points).all()
    assert np.isfinite(normals).all()


def test_real_blender_exports_and_reimports_fbx(tmp_path):
    fbx_path = tmp_path / "generated_cube.fbx"
    export_script = tmp_path / "create_fbx.py"
    export_script.write_text(
        "import bpy\n"
        "bpy.ops.object.select_all(action='SELECT')\n"
        "bpy.ops.object.delete(use_global=False)\n"
        "bpy.ops.mesh.primitive_cube_add(size=2)\n"
        "if not hasattr(bpy.ops.export_scene, 'fbx'):\n"
        "    raise RuntimeError('FBX export operator is unavailable in this Blender build.')\n"
        f"bpy.ops.export_scene.fbx(filepath={json.dumps(str(fbx_path))})\n",
        encoding="utf-8",
    )
    created = subprocess.run(
        [str(BLENDER), "--background", "--noaudio", "--factory-startup", "--python-exit-code", "1", "--python", str(export_script)],
        capture_output=True, text=True, timeout=180, check=False,
    )
    assert created.returncode == 0, (created.stderr or created.stdout)[-5000:]
    assert fbx_path.is_file(), (created.stderr or created.stdout)[-5000:]

    result = extract_mesh(BLENDER, fbx_path, tmp_path / "fbx_mesh.npz", timeout=180)
    with np.load(result["npz_path"], allow_pickle=False) as archive:
        points = archive["points"]
        normals = archive["normals"]
    assert points.ndim == 2 and points.shape[1] == 3
    assert len(points) > 0
    assert normals.shape == points.shape
    assert np.isfinite(points).all()
    assert np.isfinite(normals).all()
