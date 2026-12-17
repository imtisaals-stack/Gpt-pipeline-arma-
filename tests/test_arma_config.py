import json

import pytest

from armaforge.modules.arma_config import export_arma_config


def test_generates_generic_config_model_cfg_and_rvmat(tmp_path):
    result = export_arma_config(tmp_path, "sample_model", {"muzzle": [[0, 0, 1]]})
    assert (tmp_path / "config.cpp").is_file()
    assert (tmp_path / "model.cfg").is_file()
    assert (tmp_path / "sample_model.rvmat").is_file()
    assert result["config_cpp"].endswith("config.cpp")
    assert result["model_cfg"].endswith("model.cfg")
    assert json.loads((tmp_path / "memory_points.json").read_text()) == {"muzzle": [[0, 0, 1]]}
    config = (tmp_path / "config.cpp").read_text()
    assert "class CfgPatches" in config
    assert 'model = "\\\\armaforge\\\\addon\\\\ArmaForge\\\\sample_model.p3d";' in config
    assert "class CfgVehicles" in config
    assert "class sample_model: ThingX" in config
    assert 'units[] = {"sample_model"};' in config


def test_generates_hidden_selection_material_mapping(tmp_path):
    export_arma_config(tmp_path, "rifle", options={
        "hidden_selections": ["body", "magazine"],
        "hidden_textures": ["textures/body_co.paa", "textures/magazine_co.paa"],
        "hidden_selections_materials": ["materials/body.rvmat", "materials/magazine.rvmat"],
    })
    config = (tmp_path / "config.cpp").read_text()
    assert 'hiddenSelections[] = {"body", "magazine"};' in config
    assert 'hiddenSelectionsTextures[] = {"textures/body_co.paa", "textures/magazine_co.paa"};' in config
    assert 'hiddenSelectionsMaterials[] = {"materials/body.rvmat", "materials/magazine.rvmat"};' in config


def test_generates_weapon_class_and_model_animations(tmp_path):
    result = export_arma_config(tmp_path, "rifle", options={
        "asset_type": "weapon",
        "class_name": "AF_Rifle",
        "display_name": "ArmaForge Rifle",
        "parent_class": "Rifle_Base_F",
        "model_path": "\\armaforge\\addon\\ArmaForge\\rifle.p3d",
        "magazines": ["30Rnd_65x39_caseless_mag"],
        "skeleton_bones": [["bolt", ""], ["bolt_axis", ""]],
        "sections": ["body", "bolt"],
        "animation_sources": [{"name": "bolt_user", "source": "user", "anim_period": 0.2}],
        "animations": [{
            "name": "bolt_action", "type": "translation", "source": "reload",
            "selection": "bolt", "axis": "bolt_axis", "start_value": 0, "end_value": -0.1
        }],
    })
    config = (tmp_path / "config.cpp").read_text()
    model_cfg = (tmp_path / "model.cfg").read_text()
    assert "class CfgWeapons" in config
    assert "class AF_Rifle: Rifle_Base_F" in config
    assert "magazines[]" in config
    assert 'weapons[] = {"AF_Rifle"};' in config
    assert "class AnimationSources" in config
    assert "class bolt_user" in config
    assert 'class bolt_action' in model_cfg
    assert 'class rifle: Default' in model_cfg
    assert 'selection = "bolt"' in model_cfg
    assert result["class_name"] == "AF_Rifle"


@pytest.mark.parametrize("options", [
    {"asset_type": "unknown"},
    {"asset_type": "weapon", "class_name": "bad class"},
    {"skeleton_bones": [["only_one"]]},
    {"animations": [{"name": "bad-name", "selection": "bolt"}]},
    {"hidden_selections": ["body"], "hidden_textures": ["a", "b"]},
    {"hidden_selections": ["body"], "hidden_selections_materials": ["a", "b"]},
    {"model_path": "\\armaforge\\addon\\..\\outside.p3d"},
    {"model_path": "\\other_addon\\model.p3d"},
])
def test_rejects_invalid_configuration_options(tmp_path, options):
    with pytest.raises(ValueError):
        export_arma_config(tmp_path, "model", options=options)


def test_config_generator_validates_p3d_material_and_rvmat_file_maps(tmp_path):
    import pytest
    from armaforge.modules.arma_config import export_arma_config

    with pytest.raises(ValueError, match="p3d_materials"):
        export_arma_config(tmp_path / "bad_materials", "sample", options={
            "p3d_materials": {"Body": {"texture": "body.paa"}},
        })
    with pytest.raises(ValueError, match="rvmat_files"):
        export_arma_config(tmp_path / "bad_rvmats", "sample", options={
            "rvmat_files": {"materials/body.rvmat": ""},
        })
