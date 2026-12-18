import gc
import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from armaforge.qt_compat import QApplication, QMessageBox
from PySide2.QtCore import QEvent

from armaforge.config import Settings
from armaforge.ui import MainWindow


@pytest.fixture(scope="module")
def app():
    application = QApplication.instance() or QApplication([])
    yield application
    # Explicitly flush deferred Qt object destruction before PySide2's
    # interpreter-shutdown hooks run.  Without this, Qt 5.15.2 can finish
    # every test successfully and then crash the Python process on exit.
    application.closeAllWindows()
    application.processEvents()
    application.sendPostedEvents(None, QEvent.DeferredDelete)
    application.processEvents()
    gc.collect()


def test_main_window_builds_workbench_and_external_tools(app, monkeypatch):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    tabs = window.centralWidget()
    assert tabs.count() == 2
    assert tabs.tabText(0) == "Workbench"
    assert tabs.tabText(1) == "External Tools"
    assert window.blender_edit.text() == ""
    assert window.progress_bar.value() == 0
    assert window.cancel_button.isEnabled() is False
    assert all(not check.isChecked() for check in window.reference_lod_checks.values())
    window.close()


def test_settings_save_action_uses_values_from_ui(app, monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.blender_edit.setText(r"C:\Tools\Blender\blender.exe")
    window.output_edit.setText(str(tmp_path / "projects"))
    window.checkpoint_edit.setText(str(tmp_path / "weights.pt"))
    window.forward_axis_combo.setCurrentText("-Y")
    window.up_axis_combo.setCurrentText("+Z")
    window.scale_edit.setText("0.01")
    addon_path = tmp_path / "Arma3ObjectBuilder.zip"
    addon_path.write_bytes(b"zip placeholder")
    window.p3d_addon_edit.setText(str(addon_path))
    window.geometry_mass_edit.setText("12.5")
    window.fire_geometry_check.setChecked(True)
    window.memory_points_edit.setPlainText('{"muzzle":[1,2,3]}')
    reference_path = tmp_path / "reference.p3d"
    reference_path.write_bytes(b"MLODtest")
    window.reference_mlod_edit.setText(str(reference_path))
    saved = {}
    monkeypatch.setattr(Settings, "save", lambda self: (saved.update(settings=self) or tmp_path / "settings.json"))
    monkeypatch.setattr(QMessageBox, "information", lambda *args, **kwargs: QMessageBox.Ok)

    assert window._save_settings() is True
    assert saved["settings"].blender_executable == r"C:\Tools\Blender\blender.exe"
    assert saved["settings"].output_directory == str(tmp_path / "projects")
    assert saved["settings"].segmentation_checkpoint == str(tmp_path / "weights.pt")
    assert saved["settings"].forward_axis == "-Y"
    assert saved["settings"].up_axis == "+Z"
    assert saved["settings"].scale_factor == "0.01"
    assert saved["settings"].p3d_addon_zip == str(tmp_path / "Arma3ObjectBuilder.zip")
    assert saved["settings"].reference_mlod_path == str(reference_path)
    assert saved["settings"].reference_scaling_mode == "uniform"
    assert saved["settings"].arma_config_json == '{"asset_type":"generic"}'
    window.reference_scaling_combo.setCurrentIndex(window.reference_scaling_combo.findData("exact_xyz"))
    window.reference_lod_checks["reference_copy_geometry"].setChecked(True)
    assert window._save_settings() is True
    assert saved["settings"].reference_scaling_mode == "exact_xyz"
    assert saved["settings"].reference_copy_geometry == "true"
    window.close()


def test_invalid_scale_is_rejected_before_saving(app, monkeypatch):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.scale_edit.setText("0")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid scale"]
    window.close()



def test_invalid_p3d_addon_path_is_rejected(app, monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.p3d_addon_edit.setText(str(tmp_path / "missing.zip"))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid P3D add-on"]
    window.close()


def test_invalid_geometry_mass_is_rejected_before_saving(app, monkeypatch):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.geometry_mass_edit.setText("0")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid Geometry mass"]
    window.close()


def test_invalid_memory_lod_json_is_rejected_before_saving(app, monkeypatch):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.memory_points_edit.setPlainText("{invalid")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid Memory LOD JSON"]
    window.close()

def test_invalid_odol_reference_is_rejected_before_saving(app, monkeypatch, tmp_path):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    reference = tmp_path / "reference.p3d"
    reference.write_bytes(b"ODOLtest")
    window.reference_mlod_edit.setText(str(reference))
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid reference MLOD"]
    window.close()


def test_invalid_arma_config_json_is_rejected_before_saving(app, monkeypatch):
    monkeypatch.setattr(Settings, "load", classmethod(lambda cls: Settings()))
    window = MainWindow()
    window.arma_config_edit.setPlainText("{invalid")
    warnings = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args, **kwargs: warnings.append(args[1]))
    monkeypatch.setattr(Settings, "save", lambda self: (_ for _ in ()).throw(AssertionError("must not save")))
    assert window._save_settings() is False
    assert warnings == ["Invalid Arma config JSON"]
    window.close()
