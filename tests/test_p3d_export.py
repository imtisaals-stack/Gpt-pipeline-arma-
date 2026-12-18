import json
import subprocess
from pathlib import Path

import pytest

from armaforge.modules.p3d_export import _make_script, export_visual_lod


def _inputs(tmp_path):
    blender = tmp_path / "blender.exe"
    model = tmp_path / "weapon.obj"
    addon = tmp_path / "Arma3ObjectBuilder.zip"
    blender.touch()
    model.write_text("o weapon\\n", encoding="utf-8")
    addon.write_bytes(b"zip placeholder")
    return blender, model, addon


def test_make_script_embeds_paths_axes_and_scale(tmp_path):
    model = tmp_path / "model.obj"
    output = tmp_path / "model.p3d"
    addon = tmp_path / "addon.zip"
    script = _make_script(model, output, addon, [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                          0.01, "-Y", "+Z")
    assert json.dumps(str(model.resolve())) in script
    assert json.dumps(str(addon.resolve())) in script
    assert "scale_factor = 0.01" in script
    assert "geometry_total_mass = 1.0" in script
    assert "generate_fire_geometry = False" in script
    assert "generate_shadow_volume = False" in script
    assert "p3d_materials = {}" in script
    assert "relative_paths=not bool(p3d_materials)" in script
    assert 'material_props.texture_path = mapping["texture"]' in script
    assert "memory_points = {}" in script
    assert 'reference_scaling_mode = "uniform"' in script
    assert "mass_per_vertex = geometry_total_mass / len(bm.verts)" in script
    assert "visual_lod_ratios = [0.5, 0.25]" in script
    assert "lod_props.resolution = int(round(visual_lod_resolutions[lod_index]))" in script
    assert 'props.lod = str(lod_type)' in script
    assert 'props.resolution = int(resolution)' in script
    assert '"%s%02d" % (component_prefix, index)' in script
    assert 'bpy.ops.mesh.separate(type="LOOSE")' in script
    assert 'layers.float.new("a3ob_mass")' in script
    assert '"source_forward_axis": "-Y"' in script
    assert '"source_up_axis": "+Z"' in script
    assert "basis @ vertex.co" in script
    assert "if bpy.app.version < (2, 90, 0):" in script
    assert "ArmAToolbox/O2Script" in script
    assert "reference_copy_lods = []" in script
    assert "imported_masses = [float(vertex[imported_mass_layer]) for vertex in mass_check.verts]" in script
    assert "not math.isfinite(mass)" in script
    assert "import math" in script
    assert "sys.excepthook = _armaforge_exception_hook" in script
    assert "traceback.print_exception" in script
    assert "bpy.ops.mesh.separate(type=\"LOOSE\")" in script
    assert "Copied reference Geometry LOD contains negative vertex mass values." in script


def test_export_visual_lod_runs_and_validates_mlod(tmp_path, monkeypatch):
    blender, model, addon = _inputs(tmp_path)
    output = tmp_path / "out" / "weapon.p3d"

    def fake_run(command, **kwargs):
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(b"MLOD" + b"test")
        Path(str(output) + ".meta.json").write_text(json.dumps({
            "format": "MLOD", "lod_count": 4, "lod_types": ["0", "0", "0", "6"],
            "has_geometry_lod": True,
            "has_fire_geometry_lod": False,
            "has_memory_lod": False,
            "geometry_lod_round_trip": {
                "component_selection": "Component01",
                "mass_layer": "a3ob_mass",
                "minimum_vertex_mass": 0.25,
                "total_mass_kg": 1.0,
            },
            "lod_resolutions": [0, 1, 2, 4],
            "round_trip_validated": True,
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "round-trip ok", "")

    monkeypatch.setattr("armaforge.modules.p3d_export.subprocess.run", fake_run)
    result = export_visual_lod(blender, model, output, addon, scale=0.01,
                               forward_axis="-Y", up_axis="+Z")
    assert result["status"] == "exported"
    assert result["format"] == "MLOD"
    assert result["lod_count"] == 4
    assert result["metadata"]["lod_resolutions"] == [0, 1, 2, 4]
    assert result["metadata"]["has_geometry_lod"] is True


def test_export_visual_lod_surfaces_blender_python_traceback(tmp_path, monkeypatch):
    blender, model, addon = _inputs(tmp_path)
    output = tmp_path / "failed.p3d"

    def fake_run(command, **kwargs):
        Path(str(output) + ".error.txt").write_text(
            "Traceback (most recent call last):\\nRuntimeError: Blender 2.79 is unsupported",
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(command, 1, "", "Error: script failed")

    monkeypatch.setattr("armaforge.modules.p3d_export.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="Blender 2.79 is unsupported"):
        export_visual_lod(blender, model, output, addon)


def test_export_visual_lod_rejects_missing_output(tmp_path, monkeypatch):
    blender, model, addon = _inputs(tmp_path)
    output = tmp_path / "missing.p3d"
    monkeypatch.setattr(
        "armaforge.modules.p3d_export.subprocess.run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0, "", ""),
    )
    with pytest.raises(RuntimeError, match="did not create a P3D"):
        export_visual_lod(blender, model, output, addon)


def test_export_visual_lod_reports_timeout(tmp_path, monkeypatch):
    blender, model, addon = _inputs(tmp_path)

    def fake_run(command, **kwargs):
        raise subprocess.TimeoutExpired(command, kwargs["timeout"], stderr="hung")

    monkeypatch.setattr("armaforge.modules.p3d_export.subprocess.run", fake_run)
    with pytest.raises(TimeoutError, match="timeout"):
        export_visual_lod(blender, model, tmp_path / "weapon.p3d", addon, timeout=1)


def test_export_visual_lod_rejects_invalid_coordinate_axes(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="perpendicular"):
        export_visual_lod(blender, model, tmp_path / "weapon.p3d", addon,
                          forward_axis="+Y", up_axis="-Y")



@pytest.mark.parametrize("ratios", [
    (0.5, 0.6),
    (1.0,),
    (0.0,),
    (-0.1,),
    (float("nan"),),
])
def test_export_visual_lod_rejects_invalid_lod_ratios(tmp_path, ratios):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="Visual LOD ratios|visual LOD ratio"):
        export_visual_lod(
            blender, model, tmp_path / "weapon.p3d", addon,
            visual_lod_ratios=ratios,
        )


def test_export_visual_lod_allows_only_primary_lod(tmp_path, monkeypatch):
    blender, model, addon = _inputs(tmp_path)
    output = tmp_path / "single.p3d"

    def fake_run(command, **kwargs):
        output.write_bytes(b"MLOD" + b"test")
        Path(str(output) + ".meta.json").write_text(json.dumps({
            "format": "MLOD", "lod_count": 2,
            "lod_resolutions": [0, 1], "has_geometry_lod": True,
            "has_fire_geometry_lod": False, "has_memory_lod": False,
            "geometry_lod_round_trip": {
                "component_selection": "Component01",
                "mass_layer": "a3ob_mass",
                "minimum_vertex_mass": 0.25,
                "total_mass_kg": 1.0,
            },
            "round_trip_validated": True,
        }), encoding="utf-8")
        return subprocess.CompletedProcess(command, 0, "ok", "")

    monkeypatch.setattr("armaforge.modules.p3d_export.subprocess.run", fake_run)
    result = export_visual_lod(
        blender, model, output, addon, visual_lod_ratios=(),
    )
    assert result["lod_count"] == 2


@pytest.mark.parametrize("mass", [0, -1, float("nan"), float("inf"), 0.0001])
def test_export_visual_lod_rejects_invalid_geometry_mass(tmp_path, mass):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="Geometry LOD total mass"):
        export_visual_lod(blender, model, tmp_path / "weapon.p3d", addon,
                          geometry_total_mass=mass)


def test_export_visual_lod_rejects_invalid_memory_points(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="Memory LOD"):
        export_visual_lod(
            blender, model, tmp_path / "weapon.p3d", addon,
            memory_points={"muzzle": [1, 2]},
        )


def test_export_visual_lod_rejects_non_ascii_memory_selection(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="ASCII"):
        export_visual_lod(
            blender, model, tmp_path / "weapon.p3d", addon,
            memory_points={"müzle": [0, 0, 0]},
        )


def test_export_visual_lod_rejects_unknown_reference_scaling_mode(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="Reference scaling mode"):
        export_visual_lod(
            blender, model, tmp_path / "weapon.p3d", addon,
            reference_scaling_mode="stretch-whatever",
        )


def test_export_visual_lod_requires_reference_for_copy_selection(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="requires a reference MLOD"):
        export_visual_lod(blender, model, tmp_path / "copy.p3d", addon,
                          reference_copy_lods=("6",))


def test_export_visual_lod_rejects_unsupported_reference_copy_lod(tmp_path):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="unsupported LOD type"):
        export_visual_lod(blender, model, tmp_path / "copy.p3d", addon,
                          reference_template={"format": "MLOD"}, reference_copy_lods=("99",))


@pytest.mark.parametrize("mapping", [
    {"Body": {"texture": "textures/body.paa", "rvmat": "\\custom\\addon\\body.rvmat"}},
    {"Body": {"texture": "\\custom\\addon\\body.png", "rvmat": "\\custom\\addon\\body.rvmat"}},
    {"Body": {"texture": "\\custom\\addon\\body.paa", "rvmat": "\\custom\\addon\\body.txt"}},
    {"Body": {"texture": "\\custom\\addon\\..\\body.paa", "rvmat": "\\custom\\addon\\body.rvmat"}},
    {"Body": {"texture": "\\custom\\addon\\body.paa"}},
])
def test_export_visual_lod_rejects_invalid_p3d_material_mappings(tmp_path, mapping):
    blender, model, addon = _inputs(tmp_path)
    with pytest.raises(ValueError, match="P3D material"):
        export_visual_lod(
            blender, model, tmp_path / "weapon.p3d", addon,
            p3d_materials=mapping,
        )
