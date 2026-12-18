import json

import pytest

from armaforge.config import Settings


def test_settings_round_trip(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    settings = Settings("C:/Blender/blender.exe", "D:/Projects", "D:/model.pt", "-Y", "+Z", "0.01", "D:/Arma3ObjectBuilder.zip")
    settings.save()
    assert Settings.load() == settings


def test_missing_settings_returns_defaults(tmp_path, monkeypatch):
    monkeypatch.setattr("armaforge.config.settings_path", lambda: tmp_path / "missing.json")
    assert Settings.load() == Settings()


def test_corrupt_or_wrong_shape_settings_returns_defaults(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    target.write_text("{broken", encoding="utf-8")
    assert Settings.load() == Settings()
    target.write_text(json.dumps(["not", "an", "object"]), encoding="utf-8")
    assert Settings.load() == Settings()


def test_invalid_setting_types_return_defaults(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    target.write_text(json.dumps({"output_directory": 123}), encoding="utf-8")
    assert Settings.load() == Settings()



def test_invalid_coordinate_axes_reset_to_defaults(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    target.write_text(json.dumps({"forward_axis": "+Y", "up_axis": "-Y"}), encoding="utf-8")
    assert Settings.load() == Settings()


@pytest.mark.parametrize("scale", ["0", "-1", "nan", "not-a-number"])
def test_invalid_saved_scale_returns_defaults(tmp_path, monkeypatch, scale):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    target.write_text(json.dumps({"scale_factor": scale}), encoding="utf-8")
    assert Settings.load() == Settings()


def test_invalid_reference_scaling_mode_returns_defaults(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    target.write_text(json.dumps({"reference_scaling_mode": "nonuniformish"}), encoding="utf-8")
    assert Settings.load() == Settings()


def test_legacy_exporter_paths_persist(tmp_path, monkeypatch):
    target = tmp_path / "settings.json"
    monkeypatch.setattr("armaforge.config.settings_path", lambda: target)
    settings = Settings(legacy_armatoolbox_zip="D:/Tools/ArmAToolbox27x.zip",
                       o2script_executable="D:/ArmaTools/O2Script.exe")
    settings.save()
    loaded = Settings.load()
    assert loaded.legacy_armatoolbox_zip == settings.legacy_armatoolbox_zip
    assert loaded.o2script_executable == settings.o2script_executable
