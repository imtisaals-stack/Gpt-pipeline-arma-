import ast
from pathlib import Path

import pytest

from armaforge.modules.legacy_p3d_export import _script, export_legacy_p3d


def test_generated_legacy_blender_script_is_valid_python(tmp_path):
    model = tmp_path / "source.obj"
    output = tmp_path / "source.p3d"
    addon = tmp_path / "ArmAToolbox-blender27x.zip"
    o2script = tmp_path / "O2Script.exe"
    for path in (model, addon, o2script):
        path.write_bytes(b"placeholder")
    script = _script(model, output, addon, o2script,
                     [[1, 0, 0], [0, 1, 0], [0, 0, 1]], 1.0, 1.0)
    ast.parse(script)
    assert "bpy.app.version >= (2, 80, 0)" in script
    assert 'getattr(bpy.ops.armatoolbox, "export", None)' in script
    assert "o2ScriptProp = os.path.abspath(o2script_path)" in script
    assert 'signature != b"MLOD"' in script


def test_legacy_export_requires_existing_blender_path(tmp_path):
    with pytest.raises(FileNotFoundError, match="Blender executable"):
        export_legacy_p3d(
            tmp_path / "missing_blender.exe", tmp_path / "source.obj",
            tmp_path / "source.p3d", tmp_path / "addon.zip",
            tmp_path / "O2Script.exe",
        )


@pytest.mark.parametrize("scale,mass", [(0, 1), (-1, 1), (1, 0), (1, float("nan"))])
def test_legacy_export_rejects_invalid_numeric_settings(tmp_path, scale, mass):
    paths = [tmp_path / name for name in ("blender.exe", "source.obj", "addon.zip", "O2Script.exe")]
    for path in paths:
        path.write_bytes(b"placeholder")
    with pytest.raises(ValueError):
        export_legacy_p3d(*paths[:2], tmp_path / "out.p3d", paths[2], paths[3],
                          scale=scale, geometry_total_mass=mass)


def test_legacy_export_requires_zip_addon_and_exe_o2script(tmp_path):
    blender, model, addon, o2script = [
        tmp_path / name for name in ("blender.exe", "source.obj", "addon.py", "O2Script.txt")
    ]
    for path in (blender, model, addon, o2script):
        path.write_bytes(b"placeholder")
    with pytest.raises(ValueError, match="ZIP"):
        export_legacy_p3d(blender, model, tmp_path / "out.p3d", addon, o2script)
