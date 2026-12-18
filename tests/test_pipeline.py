import json

import numpy as np
import pytest

from armaforge import pipeline


def test_pipeline_runs_all_stages_and_writes_report(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    output = tmp_path / "output"

    def fake_extract(blender, source, destination, scale=1.0):
        np.savez(destination, points=np.array([[0, 0, 0], [1, 1, 1]], dtype=np.float32))
        return {"npz_path": str(destination), "vertex_count": 2}

    def fake_segment(source, destination, checkpoint, forward_axis="+Y", up_axis="+Z"):
        assert forward_axis == "-Y"
        assert up_axis == "+Z"
        return {"method": "test", "point_count": 2, "memory_points": {"trigger": [0, 0, 0]}}

    def fake_export(destination, name, memory, options=None):
        return {"config_cpp": str(destination / "config.cpp")}

    monkeypatch.setattr(pipeline, "extract_mesh", fake_extract)
    monkeypatch.setattr(pipeline, "run_segmentation", fake_segment)
    monkeypatch.setattr(pipeline, "export_arma_config", fake_export)

    progress = []
    report = pipeline.run_pipeline(model, "blender.exe", output, forward_axis="-Y", up_axis="+Z", progress=progress.append)
    assert progress == [0, 20, 40, 60, 80, 100]
    saved = json.loads((output / "pipeline_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "completed_with_limitations"
    assert saved["status"] == "completed_with_limitations"
    assert set(report["stages"]) == {"blender", "segmentation", "p3d_export", "arma_export", "textures", "package"}
    assert report["stages"]["p3d_export"]["status"] == "skipped"
    assert report["stages"]["textures"]["status"] == "skipped"
    assert report["stages"]["package"]["status"] == "skipped"


def test_pipeline_records_failure_without_masking_original_error(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    output = tmp_path / "output"

    def fail(*args, **kwargs):
        raise RuntimeError("simulated Blender failure")

    monkeypatch.setattr(pipeline, "extract_mesh", fail)
    with pytest.raises(RuntimeError, match="simulated Blender failure"):
        pipeline.run_pipeline(model, "blender.exe", output)

    report = json.loads((output / "pipeline_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "failed"
    assert "simulated Blender failure" in report["error"]


def test_pipeline_rejects_invalid_axes_before_blender(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\\n", encoding="utf-8")
    output = tmp_path / "output"
    called = {"extract": False}

    def unexpected_extract(*args, **kwargs):
        called["extract"] = True
        raise AssertionError("Blender must not run for an invalid coordinate frame.")

    monkeypatch.setattr(pipeline, "extract_mesh", unexpected_extract)
    with pytest.raises(ValueError, match="perpendicular"):
        pipeline.run_pipeline(model, "blender.exe", output,
                              forward_axis="+Y", up_axis="-Y")
    assert not called["extract"]



def test_pipeline_routes_blender_279_to_legacy_exporter(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    legacy_zip = tmp_path / "ArmAToolbox.zip"
    o2 = tmp_path / "O2Script.exe"
    legacy_zip.touch()
    o2.touch()
    output = tmp_path / "output"
    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (2, 79, 7))
    monkeypatch.setattr(pipeline, "extract_mesh", lambda *a, **k: {"npz_path": "mesh.npz"})
    monkeypatch.setattr(pipeline, "run_segmentation", lambda *a, **k: {"memory_points": {}})
    called = {}
    def fake_legacy(*args, **kwargs):
        called["legacy"] = True
        return {"status": "exported_with_limitations", "metadata": {"limitations": []}}
    def unexpected_modern(*args, **kwargs):
        raise AssertionError("Blender 2.79 must never invoke the modern A3OB exporter.")
    monkeypatch.setattr(pipeline, "export_legacy_p3d", fake_legacy)
    monkeypatch.setattr(pipeline, "export_visual_lod", unexpected_modern)
    monkeypatch.setattr(pipeline, "export_arma_config", lambda *a, **k: {})
    report = pipeline.run_pipeline(
        model, "blender.exe", output, legacy_armatoolbox_zip=legacy_zip,
        o2script_executable=o2, p3d_addon_zip=tmp_path / "ModernA3OB.zip",
    )
    assert called["legacy"] is True
    assert report["blender_version"] == "2.79.7"
    assert report["stages"]["p3d_export"]["status"] == "exported_with_limitations"


def test_pipeline_skips_unsupported_reference_features_on_blender_279(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\\n", encoding="utf-8")
    legacy_zip = tmp_path / "ArmAToolbox.zip"
    o2 = tmp_path / "O2Script.exe"
    reference = tmp_path / "reference.p3d"
    legacy_zip.touch()
    o2.touch()
    reference.touch()
    output = tmp_path / "output"
    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (2, 79, 7))
    monkeypatch.setattr(pipeline, "extract_mesh", lambda *a, **k: {"npz_path": "mesh.npz"})
    monkeypatch.setattr(pipeline, "run_segmentation", lambda *a, **k: {"memory_points": {}})
    calls = {}
    def fake_legacy(*args, **kwargs):
        calls["legacy"] = True
        return {"status": "exported_with_limitations", "metadata": {"limitations": []}}
    monkeypatch.setattr(pipeline, "export_legacy_p3d", fake_legacy)
    monkeypatch.setattr(pipeline, "export_arma_config", lambda *a, **k: {})
    report = pipeline.run_pipeline(
        model, "blender.exe", output,
        legacy_armatoolbox_zip=legacy_zip, o2script_executable=o2,
        reference_mlod_path=reference, reference_copy_lods=("6", "9"),
    )
    assert calls["legacy"] is True
    assert report["reference_mlod"]["status"] == "skipped_unsupported_on_blender_279"
    assert report["reference_mlod"]["requested_copy_lods"] == ["6", "9"]
    assert any("reference was ignored" in item for item in report["limitations"])


def test_pipeline_rejects_blender_279_without_legacy_tools_before_mesh_stage(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    addon = tmp_path / "ModernA3OB.zip"
    addon.touch()
    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (2, 79, 7))
    monkeypatch.setattr(
        pipeline, "extract_mesh",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("Must reject before stage 1.")),
    )
    with pytest.raises(ValueError, match="Blender 2.7x runtime"):
        pipeline.run_pipeline(model, "blender.exe", tmp_path / "out", p3d_addon_zip=addon)


def test_pipeline_rejects_legacy_addon_on_modern_blender(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    legacy_zip = tmp_path / "ArmAToolbox.zip"
    o2 = tmp_path / "O2Script.exe"
    legacy_zip.touch()
    o2.touch()
    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (3, 6, 0))
    with pytest.raises(ValueError, match="not a Blender 2.7x runtime"):
        pipeline.run_pipeline(
            model, "blender.exe", tmp_path / "out",
            legacy_armatoolbox_zip=legacy_zip, o2script_executable=o2,
        )


def test_pipeline_runs_optional_p3d_export_when_addon_is_configured(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\\n", encoding="utf-8")
    addon = tmp_path / "Arma3ObjectBuilder.zip"
    addon.write_bytes(b"zip placeholder")
    output = tmp_path / "output"

    def fake_extract(blender, source, destination, scale=1.0):
        np.savez(destination, points=np.array([[0, 0, 0], [1, 1, 1]], dtype=np.float32))
        return {"npz_path": str(destination), "vertex_count": 2}

    def fake_segment(source, destination, checkpoint, forward_axis="+Y", up_axis="+Z"):
        return {"method": "test", "point_count": 2, "memory_points": {}}

    def fake_p3d(blender, source, destination, addon_zip, **kwargs):
        assert addon_zip == addon
        assert kwargs["geometry_total_mass"] == 12.5
        assert kwargs["generate_fire_geometry"] is True
        assert kwargs["memory_points"] == {"muzzle": [0, 0, 1]}
        assert kwargs["reference_scaling_mode"] == "exact_xyz"
        assert kwargs["p3d_materials"] == {
            "Body": {
                "texture": "\\custom\\addon\\ArmaForge\\textures\\body_co.paa",
                "rvmat": "\\custom\\addon\\materials\\body.rvmat",
            }
        }
        return {"status": "exported", "format": "MLOD", "p3d_path": str(destination)}

    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (3, 6, 0))
    monkeypatch.setattr(pipeline, "extract_mesh", fake_extract)
    monkeypatch.setattr(pipeline, "run_segmentation", fake_segment)
    monkeypatch.setattr(pipeline, "export_visual_lod", fake_p3d)
    monkeypatch.setattr(pipeline, "export_arma_config", lambda *args: {"starter": True})

    report = pipeline.run_pipeline(model, "blender.exe", output, p3d_addon_zip=addon,
                                    geometry_total_mass=12.5,
                                    generate_fire_geometry=True,
                                    memory_points={"muzzle": [0, 0, 1]},
                                    reference_scaling_mode="exact_xyz",
                                    addon_prefix="custom/addon",
                                    arma_config_options={
                                        "p3d_materials": {
                                            "Body": {
                                                "texture": "\\custom\\addon\\ArmaForge\\textures\\body_co.paa",
                                                "rvmat": "\\custom\\addon\\materials\\body.rvmat",
                                            }
                                        }
                                    })
    assert report["stages"]["p3d_export"]["format"] == "MLOD"



def test_pipeline_cancels_after_current_stage_and_writes_report(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\\n", encoding="utf-8")
    output = tmp_path / "output"
    cancelled = {"requested": False}
    calls = {"segmentation": False}

    def fake_extract(blender, source, destination, scale=1.0):
        np.savez(destination, points=np.array([[0, 0, 0], [1, 1, 1]], dtype=np.float32))
        cancelled["requested"] = True
        return {"npz_path": str(destination), "vertex_count": 2}

    def fake_segment(*args, **kwargs):
        calls["segmentation"] = True
        raise AssertionError("Segmentation must not start after cancellation.")

    monkeypatch.setattr(pipeline, "extract_mesh", fake_extract)
    monkeypatch.setattr(pipeline, "run_segmentation", fake_segment)
    progress = []
    with pytest.raises(pipeline.PipelineCancelled, match="current stage"):
        pipeline.run_pipeline(
            model, "blender.exe", output,
            progress=progress.append,
            cancel_check=lambda: cancelled["requested"],
        )

    report = json.loads((output / "pipeline_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "cancelled"
    assert calls["segmentation"] is False
    assert progress == [0, 20]


def test_pipeline_runs_optional_texture_conversion_and_pbo_stages(tmp_path, monkeypatch):
    model = tmp_path / "weapon.obj"
    model.write_text("o weapon\n", encoding="utf-8")
    addon = tmp_path / "ObjectBuilder.zip"
    addon.write_bytes(b"zip")
    builder = tmp_path / "AddonBuilder.exe"
    builder.touch()
    texture_dir = tmp_path / "textures"
    texture_dir.mkdir()
    output = tmp_path / "output"

    def fake_extract(blender, source, destination, scale=1.0):
        np.savez(destination, points=np.array([[0, 0, 0], [1, 1, 1]], dtype=np.float32))
        return {"npz_path": str(destination)}

    monkeypatch.setattr(pipeline, "_detect_blender_version", lambda _: (3, 6, 0))
    monkeypatch.setattr(pipeline, "extract_mesh", fake_extract)
    monkeypatch.setattr(pipeline, "run_segmentation", lambda *a, **k: {"method": "test", "memory_points": {}})
    monkeypatch.setattr(pipeline, "export_visual_lod", lambda *a, **k: {"status": "exported", "p3d_path": str(output / "weapon.p3d")})
    def fake_config(*args, **kwargs):
        assert args[3]["addon_prefix"] == "custom/addon"
        return {"config_cpp": "config.cpp"}

    monkeypatch.setattr(pipeline, "export_arma_config", fake_config)
    monkeypatch.setattr(pipeline, "convert_texture_directory", lambda *a, **k: {"status": "converted", "count": 2})
    monkeypatch.setattr(pipeline, "prepare_addon_source", lambda *a, **k: output / "addon")
    monkeypatch.setattr(pipeline, "build_pbo", lambda *a, **k: {"status": "built", "pbo_path": "addon.pbo"})

    report = pipeline.run_pipeline(
        model, "blender.exe", output, p3d_addon_zip=addon,
        texture_conversion_enabled=True, paa_converter_executable=tmp_path / "converter.exe",
        texture_input_directory=texture_dir, pbo_build_enabled=True,
        addon_builder_executable=builder, addon_prefix="custom/addon")
    assert report["stages"]["textures"]["count"] == 2
    assert report["stages"]["package"]["status"] == "built"
