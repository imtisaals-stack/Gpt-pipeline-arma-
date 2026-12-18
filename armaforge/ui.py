from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from threading import Event

from armaforge.qt_compat import (
    QObject, QThread, Signal, QApplication, QFileDialog, QCheckBox, QComboBox,
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox,
    QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QTabWidget, QVBoxLayout, QWidget,
)

from armaforge.config import AXIS_OPTIONS, Settings
from armaforge.pipeline import PipelineCancelled, run_pipeline


class Worker(QObject):
    log = Signal(str)
    progress = Signal(int)
    succeeded = Signal(dict)
    failed = Signal(str)
    cancelled = Signal(str)

    def __init__(self, model: str, settings: Settings):
        super().__init__()
        self.model, self.settings = model, settings
        self.cancel_event = Event()

    def request_cancel(self):
        self.cancel_event.set()

    def run(self):
        try:
            result = run_pipeline(
                self.model,
                self.settings.blender_executable,
                self.settings.output_directory,
                checkpoint=self.settings.segmentation_checkpoint or None,
                forward_axis=self.settings.forward_axis,
                up_axis=self.settings.up_axis,
                scale=float(self.settings.scale_factor),
                geometry_total_mass=float(self.settings.geometry_mass_kg),
                generate_fire_geometry=self.settings.fire_geometry_enabled == "true",
                generate_shadow_volume=self.settings.shadow_volume_enabled == "true",
                memory_points=json.loads(self.settings.memory_points_json),
                legacy_armatoolbox_zip=self.settings.legacy_armatoolbox_zip or None,
                o2script_executable=self.settings.o2script_executable or None,
                arma_config_options=json.loads(self.settings.arma_config_json),
                paa_converter_executable=self.settings.paa_converter_executable or None,
                texture_input_directory=self.settings.texture_input_directory or None,
                texture_conversion_enabled=self.settings.texture_conversion_enabled == "true",
                texture_conversion_recursive=self.settings.texture_conversion_recursive == "true",
                log=self.log.emit,
                progress=self.progress.emit,
                cancel_check=self.cancel_event.is_set,
            )
            self.succeeded.emit(result)
        except PipelineCancelled as exc:
            self.cancelled.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("GPT Pipeline Arma")
        self.resize(950, 680)
        self.settings = Settings.load()
        self.model_path = ""
        self.thread = None
        self.worker = None
        tabs = QTabWidget()
        tabs.addTab(self._workbench(), "Workbench")
        tabs.addTab(self._tools(), "External Tools")
        self.setCentralWidget(tabs)

    def _workbench(self):
        page, layout = QWidget(), QVBoxLayout()
        page.setLayout(layout)
        row = QHBoxLayout()
        self.model_edit = QLineEdit()
        self.model_edit.setReadOnly(True)
        choose = QPushButton("Choose OBJ / FBX")
        choose.clicked.connect(self._choose_model)
        row.addWidget(self.model_edit, 1)
        row.addWidget(choose)
        layout.addLayout(row)

        self.status_label = QLabel("Ready")
        layout.addWidget(self.status_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        layout.addWidget(self.progress_bar)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        layout.addWidget(self.log_view, 1)

        actions = QHBoxLayout()
        self.run_button = QPushButton("Run pipeline")
        self.run_button.clicked.connect(self._run)
        self.cancel_button = QPushButton("Cancel after current stage")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        actions.addWidget(self.run_button)
        actions.addWidget(self.cancel_button)
        layout.addLayout(actions)
        return page

    def _tools(self):
        # The External Tools form is taller than many laptop displays. Keep it
        # inside a resizable scroll area so every setting remains reachable.
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        form = QFormLayout(content)
        scroll.setWidget(content)
        page_layout.addWidget(scroll)
        self.tools_scroll_area = scroll
        self.blender_edit = QLineEdit(self.settings.blender_executable)
        browse_blender = QPushButton("Browse")
        browse_blender.clicked.connect(self._choose_blender)
        blender_row = QHBoxLayout()
        blender_row.addWidget(self.blender_edit, 1)
        blender_row.addWidget(browse_blender)
        form.addRow("Blender executable", blender_row)

        self.output_edit = QLineEdit(self.settings.output_directory)
        browse_output = QPushButton("Browse")
        browse_output.clicked.connect(self._choose_output)
        output_row = QHBoxLayout()
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(browse_output)
        form.addRow("Output directory", output_row)

        self.checkpoint_edit = QLineEdit(self.settings.segmentation_checkpoint)
        form.addRow("Optional checkpoint", self.checkpoint_edit)

        self.forward_axis_combo = QComboBox()
        self.forward_axis_combo.addItems(AXIS_OPTIONS)
        self.forward_axis_combo.setCurrentText(self.settings.forward_axis)
        form.addRow("Model forward axis", self.forward_axis_combo)

        self.up_axis_combo = QComboBox()
        self.up_axis_combo.addItems(AXIS_OPTIONS)
        self.up_axis_combo.setCurrentText(self.settings.up_axis)
        form.addRow("Model up axis", self.up_axis_combo)

        self.scale_edit = QLineEdit(self.settings.scale_factor)
        form.addRow("Model scale factor", self.scale_edit)

        self.geometry_mass_edit = QLineEdit(self.settings.geometry_mass_kg)
        form.addRow("Geometry LOD total mass (kg)", self.geometry_mass_edit)

        self.fire_geometry_check = QCheckBox("Generate Fire Geometry convex-hull proxy")
        self.fire_geometry_check.setChecked(self.settings.fire_geometry_enabled == "true")
        form.addRow("Fire Geometry", self.fire_geometry_check)
        form.addRow(QLabel("Disconnected source islands become separate convex components. Connected concavities still require manual refinement."))

        self.shadow_volume_check = QCheckBox("Generate Shadow Volume LOD (10000)")
        self.shadow_volume_check.setChecked(self.settings.shadow_volume_enabled == "true")
        form.addRow("Shadow Volume", self.shadow_volume_check)
        form.addRow(QLabel("Creates an inset, triangulated convex hull as a starting shadow proxy. Inspect its silhouette and linkage in Object Builder and in-game."))

        self.memory_points_edit = QPlainTextEdit()
        self.memory_points_edit.setPlainText(self.settings.memory_points_json)
        self.memory_points_edit.setMaximumBlockCount(200)
        form.addRow("Memory LOD points (JSON)", self.memory_points_edit)
        form.addRow(QLabel('Use {"muzzle":[x,y,z]} or {"axis":[[x1,y1,z1],[x2,y2,z2]]}. Coordinates use the source model axes and units.'))

        self.arma_config_edit = QPlainTextEdit()
        self.arma_config_edit.setPlainText(self.settings.arma_config_json)
        self.arma_config_edit.setMaximumHeight(170)
        form.addRow("Arma addon config / model.cfg options (JSON)", self.arma_config_edit)
        form.addRow(QLabel('Configure asset_type, class_name, parent_class, model_path, skeleton_bones, sections and animations. See README for examples.'))

        self.texture_conversion_check = QCheckBox("Enable PAA ↔ PNG texture conversion stage")
        self.texture_conversion_check.setChecked(self.settings.texture_conversion_enabled == "true")
        form.addRow("Texture conversion", self.texture_conversion_check)
        self.paa_converter_edit = QLineEdit(self.settings.paa_converter_executable)
        browse_converter = QPushButton("Browse")
        browse_converter.clicked.connect(self._choose_converter)
        converter_row = QHBoxLayout()
        converter_row.addWidget(self.paa_converter_edit, 1)
        converter_row.addWidget(browse_converter)
        form.addRow("PAA converter executable", converter_row)
        self.texture_directory_edit = QLineEdit(self.settings.texture_input_directory)
        browse_texture_dir = QPushButton("Browse")
        browse_texture_dir.clicked.connect(self._choose_texture_directory)
        texture_dir_row = QHBoxLayout()
        texture_dir_row.addWidget(self.texture_directory_edit, 1)
        texture_dir_row.addWidget(browse_texture_dir)
        form.addRow("Texture source directory", texture_dir_row)
        self.texture_recursive_check = QCheckBox("Scan texture folders recursively")
        self.texture_recursive_check.setChecked(self.settings.texture_conversion_recursive == "true")
        form.addRow(self.texture_recursive_check)

        form.addRow(QLabel("This build exports editable MLOD P3D and generates config/material files. PBO packing and binarization are intentionally left for your later Arma Tools workflow."))

        self.legacy_armatoolbox_edit = QLineEdit(self.settings.legacy_armatoolbox_zip)
        browse_legacy_armatoolbox = QPushButton("Browse")
        browse_legacy_armatoolbox.clicked.connect(self._choose_legacy_armatoolbox)
        legacy_armatoolbox_row = QHBoxLayout()
        legacy_armatoolbox_row.addWidget(self.legacy_armatoolbox_edit, 1)
        legacy_armatoolbox_row.addWidget(browse_legacy_armatoolbox)
        form.addRow("ArmAToolbox Blender 2.7x ZIP", legacy_armatoolbox_row)

        self.o2script_edit = QLineEdit(self.settings.o2script_executable)
        browse_o2script = QPushButton("Browse")
        browse_o2script.clicked.connect(self._choose_o2script)
        o2script_row = QHBoxLayout()
        o2script_row.addWidget(self.o2script_edit, 1)
        o2script_row.addWidget(browse_o2script)
        form.addRow("O2Script.exe", o2script_row)
        form.addRow(QLabel("The 2.79b legacy exporter currently generates Visual and convex-hull Geometry LODs. Other LOD types and reference fitting are not supported by this adapter yet."))

        save = QPushButton("Save settings")
        save.clicked.connect(self._save_settings)
        form.addRow(save)
        form.addRow(QLabel("Blender must be installed separately."))
        return page

    def _choose_model(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose model", "", "3D models (*.obj *.fbx)"
        )
        if path:
            self.model_path = path
            self.model_edit.setText(path)

    def _choose_blender(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Blender executable", "", "Applications (*.exe);;All files (*)"
        )
        if path:
            self.blender_edit.setText(path)

    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "Choose output folder")
        if path:
            self.output_edit.setText(path)

    def _choose_converter(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose PAA to PNG converter executable", "", "Applications (*.exe);;All files (*)"
        )
        if path:
            self.paa_converter_edit.setText(path)

    def _choose_texture_directory(self):
        path = QFileDialog.getExistingDirectory(self, "Choose texture source directory")
        if path:
            self.texture_directory_edit.setText(path)

    def _choose_legacy_armatoolbox(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose ArmAToolbox Blender 2.7x add-on ZIP", "",
            "ZIP archives (*.zip)"
        )
        if path:
            self.legacy_armatoolbox_edit.setText(path)

    def _choose_o2script(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose O2Script.exe", "", "Applications (*.exe);;All files (*)"
        )
        if path:
            self.o2script_edit.setText(path)

    def _save_settings(self) -> bool:
        candidate = Settings(
            blender_executable=self.blender_edit.text().strip(),
            output_directory=self.output_edit.text().strip(),
            segmentation_checkpoint=self.checkpoint_edit.text().strip(),
            forward_axis=self.forward_axis_combo.currentText(),
            up_axis=self.up_axis_combo.currentText(),
            scale_factor=self.scale_edit.text().strip(),
            legacy_armatoolbox_zip=self.legacy_armatoolbox_edit.text().strip(),
            o2script_executable=self.o2script_edit.text().strip(),
            geometry_mass_kg=self.geometry_mass_edit.text().strip(),
            fire_geometry_enabled="true" if self.fire_geometry_check.isChecked() else "false",
            memory_points_json=self.memory_points_edit.toPlainText().strip() or "{}",
            shadow_volume_enabled="true" if self.shadow_volume_check.isChecked() else "false",
            arma_config_json=self.arma_config_edit.toPlainText().strip() or '{"asset_type":"generic"}',
            paa_converter_executable=self.paa_converter_edit.text().strip(),
            texture_input_directory=self.texture_directory_edit.text().strip(),
            texture_conversion_enabled="true" if self.texture_conversion_check.isChecked() else "false",
            texture_conversion_recursive="true" if self.texture_recursive_check.isChecked() else "false",
        )
        try:
            scale_value = float(candidate.scale_factor)
        except ValueError:
            QMessageBox.warning(
                self, "Invalid scale",
                "Model scale factor must be a number greater than zero."
            )
            return False
        if not math.isfinite(scale_value) or scale_value <= 0:
            QMessageBox.warning(
                self, "Invalid scale",
                "Model scale factor must be a finite number greater than zero."
            )
            return False
        candidate.scale_factor = str(scale_value)
        try:
            geometry_mass = float(candidate.geometry_mass_kg)
        except ValueError:
            QMessageBox.warning(self, "Invalid Geometry mass", "Geometry LOD total mass must be a number of at least 0.001 kg.")
            return False
        if not math.isfinite(geometry_mass) or geometry_mass < 0.001:
            QMessageBox.warning(self, "Invalid Geometry mass", "Geometry LOD total mass must be finite and at least 0.001 kg.")
            return False
        candidate.geometry_mass_kg = str(geometry_mass)
        try:
            memory_points = json.loads(candidate.memory_points_json)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Memory LOD JSON", f"Memory LOD points must be valid JSON: {exc}")
            return False
        if not isinstance(memory_points, dict):
            QMessageBox.warning(self, "Invalid Memory LOD JSON", "Memory LOD points must be a JSON object mapping selection names to coordinates.")
            return False
        candidate.memory_points_json = json.dumps(memory_points, separators=(",", ":"))
        try:
            arma_config = json.loads(candidate.arma_config_json)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid Arma config JSON", f"Arma config options must be valid JSON: {exc}")
            return False
        if not isinstance(arma_config, dict):
            QMessageBox.warning(self, "Invalid Arma config JSON", "Arma config options must be a JSON object.")
            return False
        candidate.arma_config_json = json.dumps(arma_config, separators=(",", ":"))
        if candidate.forward_axis[-1] == candidate.up_axis[-1]:
            QMessageBox.warning(
                self, "Invalid coordinate frame",
                "Forward and up axes must use different base axes."
            )
            return False
        if candidate.texture_conversion_enabled == "true":
            converter = Path(candidate.paa_converter_executable)
            texture_dir = Path(candidate.texture_input_directory)
            if not converter.is_file() or converter.suffix.lower() != ".exe":
                QMessageBox.warning(self, "Invalid texture converter", "Select an existing PAA_to_PNG.exe, or disable texture conversion.")
                return False
            if not texture_dir.is_dir():
                QMessageBox.warning(self, "Invalid texture directory", "Select an existing folder containing .paa and/or .png files.")
                return False
        if candidate.legacy_armatoolbox_zip:
            legacy_addon_path = Path(candidate.legacy_armatoolbox_zip)
            if not legacy_addon_path.is_file() or legacy_addon_path.suffix.lower() != ".zip":
                QMessageBox.warning(self, "Invalid legacy ArmAToolbox add-on", "Select the Blender 2.7x ArmAToolbox ZIP, or leave this field blank.")
                return False
        if candidate.o2script_executable:
            o2script_path = Path(candidate.o2script_executable)
            if not o2script_path.is_file() or o2script_path.suffix.lower() != ".exe":
                QMessageBox.warning(self, "Invalid O2Script path", "Select an existing O2Script.exe, or leave this field blank.")
                return False
        if bool(candidate.legacy_armatoolbox_zip) != bool(candidate.o2script_executable):
            QMessageBox.warning(self, "Incomplete legacy exporter setup", "Configure both the ArmAToolbox Blender 2.7x ZIP and O2Script.exe, or clear both fields.")
            return False
        if not candidate.output_directory:
            QMessageBox.warning(
                self, "Invalid settings", "Output directory cannot be empty."
            )
            return False
        try:
            path = candidate.save()
        except OSError as exc:
            QMessageBox.critical(
                self, "Settings error", f"Settings were not saved: {exc}"
            )
            return False
        self.settings = candidate
        QMessageBox.information(self, "Settings saved", f"Saved: {path}")
        return True

    
    def _run(self):
        if not self.model_path:
            QMessageBox.warning(self, "Missing input", "Choose an OBJ or FBX file.")
            return
        if not self._save_settings():
            return
        if not self.settings.blender_executable:
            QMessageBox.warning(
                self, "Blender not configured",
                "Set the Blender executable under External Tools."
            )
            return

        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.progress_bar.setValue(0)
        self.status_label.setText("Starting pipeline...")
        self.log_view.clear()
        self.thread = QThread(self)
        self.worker = Worker(self.model_path, self.settings)
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.log.connect(self.log_view.appendPlainText)
        self.worker.progress.connect(self._update_progress)
        self.worker.succeeded.connect(self._success)
        self.worker.failed.connect(self._failure)
        self.worker.cancelled.connect(self._cancelled)
        self.worker.succeeded.connect(self.thread.quit)
        self.worker.failed.connect(self.thread.quit)
        self.worker.cancelled.connect(self.thread.quit)
        self.thread.finished.connect(self._cleanup)
        self.thread.start()

    def _update_progress(self, value: int):
        self.progress_bar.setValue(value)
        self.status_label.setText(f"Stage milestone: {value}%")

    def _cancel(self):
        if self.worker:
            self.worker.request_cancel()
            self.cancel_button.setEnabled(False)
            self.status_label.setText(
                "Cancellation requested; waiting for the current stage to finish."
            )

    def _success(self, result):
        self.progress_bar.setValue(100)
        self.status_label.setText(f"Finished: {result['status']}")
        self.log_view.appendPlainText(f"Pipeline status: {result['status']}")

    def _failure(self, message):
        self.status_label.setText("Pipeline failed")
        self.log_view.appendPlainText(message)
        QMessageBox.critical(self, "Pipeline failed", message)

    def _cancelled(self, message):
        self.status_label.setText("Cancelled after current stage")
        self.log_view.appendPlainText(message)

    def closeEvent(self, event):
        if self.thread and self.thread.isRunning():
            self._cancel()
            self.status_label.setText(
                "Close requested; waiting for the current stage to finish."
            )
            event.ignore()
            return
        event.accept()

    def _cleanup(self):
        self.run_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        if self.worker:
            self.worker.deleteLater()
        if self.thread:
            self.thread.deleteLater()
        self.worker = self.thread = None


def main():
    app = QApplication(sys.argv)
    window = MainWindow()
    window.showMaximized()
    return app.exec()
