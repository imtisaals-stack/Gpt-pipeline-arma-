import json
import os
import struct
import subprocess
from pathlib import Path

import numpy as np
import pytest

from armaforge.modules.blender_stage import (
    _convert_blender_raw, _make_script, _validate_mesh_archive, extract_mesh,
)


def _write_raw(path):
    points = np.array([[0, 0, 0], [1, 2, 3]], dtype="<f4")
    with path.open("wb") as handle:
        handle.write(struct.pack("<I", len(points)))
        points.tofile(handle)
        points.tofile(handle)
    Path(str(path) + ".meta.json").write_text(
        json.dumps({"mesh_objects": 1, "blender_version": "test"}),
        encoding="utf-8",
    )


def _inputs(tmp_path):
    blender = tmp_path / "blender.exe"
    model = tmp_path / "sample.obj"
    blender.touch()
    model.write_text("o sample\n", encoding="utf-8")
    return blender, model


def test_script_quotes_paths_and_uses_safe_normal_transform(tmp_path):
    # Windows forbids quotation marks in filenames (WinError 123), so use
    # spaces there while retaining the embedded-quote regression case on POSIX.
    filename = "model with spaces.obj" if os.name == "nt" else 'model "quoted".obj'
    model = tmp_path / filename
    output = tmp_path / "mesh.meshraw"
    script = _make_script(model, output, 0.01)
    assert f"model_path = {json.dumps(str(model.resolve()))}" in script
    assert "inverted().transposed()" in script
    assert "0.01" in script
    assert "import numpy" not in script
    assert "array.array" in script
    assert "bpy.app.version < (2, 80, 0)" in script
    assert "obj.to_mesh(scene, True, 'PREVIEW')" in script
    assert "bpy.context.evaluated_depsgraph_get()" in script


def test_extract_mesh_runs_and_validates_output(tmp_path, monkeypatch):
    blender, model = _inputs(tmp_path)
    output = tmp_path / "out" / "mesh.npz"

    def fake_run(command, **kwargs):
        _write_raw(output.with_suffix(".meshraw"))
        return subprocess.CompletedProcess(command, 0, "done", "")

    monkeypatch.setattr("armaforge.modules.blender_stage.subprocess.run", fake_run)
    result = extract_mesh(blender, model, output)
    assert result["vertex_count"] == 2
    assert result["npz_path"] == str(output)
    assert result["metadata"]["blender_version"] == "test"
    with np.load(output, allow_pickle=False) as archive:
        assert archive["points"].shape == (2, 3)
        assert archive["normals"].shape == (2, 3)


def test_extract_mesh_timeout_is_reported(tmp_path, monkeypatch):
    blender, model = _inputs(tmp_path)

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], stderr="stuck")

    monkeypatch.setattr("armaforge.modules.blender_stage.subprocess.run", fake_run)
    with pytest.raises(TimeoutError, match="timeout"):
        extract_mesh(blender, model, tmp_path / "mesh.npz", timeout=1)


def test_extract_mesh_nonzero_exit_is_reported(tmp_path, monkeypatch):
    blender, model = _inputs(tmp_path)
    monkeypatch.setattr(
        "armaforge.modules.blender_stage.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 2, "", "bad import"),
    )
    with pytest.raises(RuntimeError, match="bad import"):
        extract_mesh(blender, model, tmp_path / "mesh.npz")


def test_extract_mesh_rejects_missing_output_and_stale_npz(tmp_path, monkeypatch):
    blender, model = _inputs(tmp_path)
    output = tmp_path / "mesh.npz"
    np.savez(output, points=np.ones((2, 3)), normals=np.ones((2, 3)))
    monkeypatch.setattr(
        "armaforge.modules.blender_stage.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, "", ""),
    )
    with pytest.raises(RuntimeError, match="did not create"):
        extract_mesh(blender, model, output)
    assert not output.exists()


def test_raw_converter_rejects_truncated_data(tmp_path):
    raw = tmp_path / "broken.meshraw"
    raw.write_bytes(struct.pack("<I", 2) + b"\x00\x00")
    with pytest.raises(RuntimeError, match="truncated or malformed"):
        _convert_blender_raw(raw, tmp_path / "mesh.npz", tmp_path / "missing.json")


def test_archive_rejects_invalid_shapes(tmp_path):
    path = tmp_path / "bad.npz"
    np.savez(path, points=np.ones((2, 2)), normals=np.ones((2, 2)))
    with pytest.raises(RuntimeError, match="Nx3"):
        _validate_mesh_archive(path)


def test_extract_mesh_rejects_invalid_scale(tmp_path):
    blender, model = _inputs(tmp_path)
    with pytest.raises(ValueError, match="finite positive"):
        extract_mesh(blender, model, tmp_path / "mesh.npz", scale=float("nan"))
