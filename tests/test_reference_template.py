import json
import subprocess
from pathlib import Path

import pytest

from armaforge.modules.reference_template import _REFERENCE_PARSE_SCRIPT, inspect_reference_mlod


def test_reference_script_uses_legacy_armatoolbox_on_blender_279():
    assert "legacy_blender = bpy.app.version < (2, 80, 0)" in _REFERENCE_PARSE_SCRIPT
    assert 'bpy.ops.wm.addon_enable(module="ArmaToolbox")' in _REFERENCE_PARSE_SCRIPT
    assert 'getattr(bpy.ops.armatoolbox, "import", None)' in _REFERENCE_PARSE_SCRIPT
    compile(_REFERENCE_PARSE_SCRIPT, "inspect_reference.py", "exec")
    assert 'obj.armaObjProps' in _REFERENCE_PARSE_SCRIPT
    assert 'bpy.ops.a3ob.import_p3d(filepath=reference_path)' in _REFERENCE_PARSE_SCRIPT


def _files(tmp_path):
    blender = tmp_path / "blender.exe"
    reference = tmp_path / "reference.p3d"
    addon = tmp_path / "ObjectBuilder.zip"
    blender.touch()
    reference.write_bytes(b"MLODtest")
    addon.write_bytes(b"zip")
    return blender, reference, addon


def test_reference_parser_rejects_odol_before_starting_blender(tmp_path, monkeypatch):
    blender, reference, addon = _files(tmp_path)
    reference.write_bytes(b"ODOLtest")
    called = []
    monkeypatch.setattr("armaforge.modules.reference_template.subprocess.run",
                        lambda *args, **kwargs: called.append(True))
    with pytest.raises(ValueError, match="editable MLOD"):
        inspect_reference_mlod(blender, reference, addon)
    assert called == []


def test_reference_parser_extracts_metadata_from_blender_process(tmp_path, monkeypatch):
    blender, reference, addon = _files(tmp_path)

    def fake_run(command, **kwargs):
        script = Path(command[-1])
        output_json = script.parent / "reference_template.json"
        output_json.write_text(json.dumps({
            "format": "MLOD",
            "reference_path": str(reference),
            "dimensions": [2.0, 1.0, 3.0],
            "bounds_min": [-1.0, -0.5, -1.5],
            "bounds_max": [1.0, 0.5, 1.5],
            "bounds_center": [0.0, 0.0, 0.0],
            "origin": [0.0, 0.0, 0.0],
            "lod_count": 2,
            "lods": [{"lod": "0", "resolution": 1.0}],
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr("armaforge.modules.reference_template.subprocess.run", fake_run)
    metadata = inspect_reference_mlod(blender, reference, addon)
    assert metadata["format"] == "MLOD"
    assert metadata["dimensions"] == [2.0, 1.0, 3.0]
    assert metadata["origin"] == [0.0, 0.0, 0.0]


def test_reference_parser_rejects_missing_blender(tmp_path):
    _, reference, addon = _files(tmp_path)
    with pytest.raises(FileNotFoundError, match="Blender executable"):
        inspect_reference_mlod(tmp_path / "missing.exe", reference, addon)
