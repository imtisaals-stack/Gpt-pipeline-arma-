"""Real P3D exporter test. Requires Blender and the Arma 3 Object Builder add-on ZIP."""
import os
from pathlib import Path

import pytest

from armaforge.modules.p3d_export import export_visual_lod


BLENDER = os.environ.get("BLENDER_EXECUTABLE")
ADDON_ZIP = os.environ.get("A3OB_ADDON_ZIP")
pytestmark = pytest.mark.skipif(
    not BLENDER or not ADDON_ZIP,
    reason="BLENDER_EXECUTABLE and A3OB_ADDON_ZIP are required",
)


def test_pipeline_exports_and_reimports_visual_lod_mlod(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_triangle.obj"
    output = tmp_path / "triangle.p3d"
    result = export_visual_lod(
        BLENDER, fixture, output, ADDON_ZIP,
        scale=0.01, forward_axis="+Y", up_axis="+Z", timeout=240,
    )
    assert output.is_file()
    assert output.read_bytes()[:4] == b"MLOD"
    assert result["format"] == "MLOD"
    assert result["lod_count"] == 3
    assert result["metadata"]["lod_resolutions"] == [1, 2, 4]
    assert len(result["metadata"]["generated_visual_lods"]) == 3
    assert result["metadata"]["round_trip_validated"] is True
    assert result["metadata"]["scale_factor"] == 0.01
    assert result["metadata"]["coordinate_frame"]["target_forward_axis"] == "+Y"
