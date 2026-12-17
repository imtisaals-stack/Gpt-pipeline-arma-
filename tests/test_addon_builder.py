import subprocess

from armaforge.modules.addon_builder import build_pbo, prepare_addon_source


def test_prepare_addon_source_stages_config_model_and_paa(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "config.cpp").write_text("class CfgPatches {};")
    (output / "model.cfg").write_text("class CfgModels {};")
    (output / "sample.rvmat").write_text("PixelShaderID = \"Super\";")
    p3d = output / "sample.p3d"
    p3d.write_bytes(b"MLODtest")
    textures = tmp_path / "textures"
    (textures / "weapons").mkdir(parents=True)
    (textures / "weapons" / "body.paa").write_bytes(b"PAA")
    source = prepare_addon_source(output, p3d, {"model_path": "\\custom\\addon\\ArmaForge\\sample.p3d"},
                                  textures, "custom/addon", recursive_textures=True)
    assert (source / "config.cpp").is_file()
    assert (source / "model.cfg").is_file()
    assert (source / "ArmaForge" / "sample.p3d").is_file()
    assert (source / "ArmaForge" / "sample.rvmat").is_file()
    assert (source / "ArmaForge" / "textures" / "weapons" / "body.paa").is_file()
    assert (source / "$PBOPREFIX$").read_text().strip() == "custom\\addon"


def test_build_pbo_constructs_command_and_checks_output(tmp_path, monkeypatch):
    builder = tmp_path / "AddonBuilder.exe"
    builder.touch()
    source = tmp_path / "addon"
    source.mkdir()
    (source / "config.cpp").write_text("class CfgPatches {};")
    output = tmp_path / "pbo"
    output.mkdir()
    stale = output / "addon.pbo"
    stale.write_bytes(b"old PBO")

    def fake_run(command, **kwargs):
        assert not stale.exists()
        output.mkdir(parents=True, exist_ok=True)
        (output / "addon.pbo").write_bytes(b"PBO")
        assert "-prefix=custom\\addon" in command
        assert "-packonly" in command
        return subprocess.CompletedProcess(command, 0, "packed", "")

    monkeypatch.setattr("armaforge.modules.addon_builder.subprocess.run", fake_run)
    result = build_pbo(builder, source, output, "custom/addon", pack_only=True)
    assert result["status"] == "built"
    assert result["pbo_path"].endswith("addon.pbo")
    assert result["binarization_status"] == "skipped"


def test_prepare_addon_source_stages_custom_rvmat_and_checks_local_references(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "config.cpp").write_text("class CfgPatches {};", encoding="utf-8")
    p3d = output / "sample.p3d"
    p3d.write_bytes(b"MLODtest")
    texture_root = tmp_path / "texture_input"
    texture_root.mkdir()
    (texture_root / "body_co.paa").write_bytes(b"PAA")
    custom_rvmat = tmp_path / "body.rvmat"
    custom_rvmat.write_text('PixelShaderID = "Super";', encoding="utf-8")
    options = {
        "model_path": "\\custom\\addon\\ArmaForge\\sample.p3d",
        "hidden_selections": ["body"],
        "hidden_textures": ["\\custom\\addon\\ArmaForge\\textures\\body_co.paa"],
        "hidden_selections_materials": ["\\custom\\addon\\materials\\body.rvmat"],
        "rvmat_files": {"materials/body.rvmat": str(custom_rvmat)},
        "p3d_materials": {
            "Body": {
                "texture": "\\custom\\addon\\ArmaForge\\textures\\body_co.paa",
                "rvmat": "\\custom\\addon\\materials\\body.rvmat",
            }
        },
        "rvmat_textures": {"stage1": "\\custom\\addon\\ArmaForge\\textures\\body_co.paa"},
    }
    source = prepare_addon_source(
        output, p3d, options, texture_root, "custom/addon",
    )
    assert (source / "materials" / "body.rvmat").is_file()
    assert (source / "ArmaForge" / "textures" / "body_co.paa").is_file()


def test_prepare_addon_source_rejects_missing_custom_rvmat_reference(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    (output / "config.cpp").write_text("class CfgPatches {};", encoding="utf-8")
    p3d = output / "sample.p3d"
    p3d.write_bytes(b"MLODtest")
    options = {
        "hidden_selections": ["body"],
        "hidden_selections_materials": ["materials/missing.rvmat"],
    }
    import pytest
    with pytest.raises(FileNotFoundError, match="not staged"):
        prepare_addon_source(output, p3d, options)


def test_prepare_addon_source_rejects_traversal_prefix_before_deleting_files(tmp_path):
    output = tmp_path / "output"
    output.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "keep.txt"
    sentinel.write_text("keep", encoding="utf-8")
    p3d = output / "sample.p3d"
    p3d.write_bytes(b"MLODtest")
    import pytest
    with pytest.raises(ValueError, match="safe relative virtual path"):
        prepare_addon_source(output, p3d, addon_prefix="../outside")
    assert sentinel.read_text(encoding="utf-8") == "keep"
