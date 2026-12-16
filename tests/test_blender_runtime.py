"""Opt-in integration test. Set BLENDER_EXECUTABLE to a real blender binary."""
import os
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
