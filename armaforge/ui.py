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
from armaforge.modules.reference_preview import preview_reference_fit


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
                p3d_addon_zip=self.settings.p3d_addon_zip or None,
                legacy_armatoolbox_zip=self.settings.legacy_armatoolbox_zip or None,
                o2script_executable=self.settings.o2script_executable or None,
                reference_mlod_path=self.settings.reference_mlod_path or None,
                reference_scaling_mode=self.settings.reference_scaling_mode,
                reference_copy_lods=tuple(lod for key, lod in (("reference_copy_geometry", "6"), ("reference_copy_fire_geometry", "15"), ("reference_copy_memory", "9"), ("reference_copy_land_contact", "3"), ("reference_copy_roadway", "2"), ("reference_copy_paths", "4"), ("reference_copy_hitpoints", "16"), ("reference_copy_view_geometry", "32"), ("reference_copy_shadow_volume", "10000")) if getattr(self.settings, key) == "true"),
                arma_config_options=json.loads(self.settings.arma_config_json),
                paa_converter_executable=self.settings.paa_converter_executable or None,
                texture_input_directory=self.settings.texture_input_directory or None,
                texture_conversion_enabled=self.settings.texture_conversion_enabled == "true",
                texture_conversion_recursive=self.settings.texture_conversion_recursive == "true",
                pbo_build_enabled=self.settings.pbo_build_enabled == "true",
                addon_builder_executable=self.settings.addon_builder_executable or None,
                addon_prefix=self.settings.addon_prefix,
                addon_project_root=self.settings.addon_project_root or None,
                binarize_executable=self.settings.binarize_executable or None,
                addon_signing_key=self.settings.addon_signing_key or None,
                addon_pack_only=self.settings.addon_pack_only == "true",
                log=self.log.emit,
                progress=self.progress.emit,
                cancel_check=self.cancel_event.is_set,
            )
            self.succeeded.emit(result)
        except PipelineCancelled as exc:
            self.cancelled.emit(str(exc))
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class PreviewWorker(QObject):
    log = Signal(str)
    succeeded = Signal(dict)
    failed = Signal(str)

    def __init__(self, model: str, settings: Settings):
        super().__init__()
        self.model, self.settings = model, settings

    def run(self):
        try:
            result = preview_reference_fit(
                self.settings.blender_executable, self.model,
                self.settings.reference_mlod_path, self.settings.p3d_addon_zip,
                scale=float(self.settings.scale_factor),
                forward_axis=self.settings.forward_axis,
                up_axis=self.settings.up_axis,
                scaling_mode=self.settings.reference_scaling_mode,
                log=self.log.emit)
            self.succeeded.emit(result)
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
        self.preview_thread = None
        self.preview_worker = None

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
        self.preview_button = QPushButton("Preview reference fit")
        self.preview_button.clicked.connect(self._preview_reference)
        self.preview_result_label = QLabel("Reference fit preview: not run")
        layout.addWidget(self.preview_result_label)
        self.cancel_button = QPushButton("Cancel after current stage")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        actions.addWidget(self.preview_button)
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

        self.pbo_build_check = QCheckBox("Build and binarize an Arma PBO after export")
        self.pbo_build_check.setChecked(self.settings.pbo_build_enabled == "true")
        form.addRow("Addon packaging", self.pbo_build_check)
        self.addon_builder_edit = QLineEdit(self.settings.addon_builder_executable)
        browse_builder = QPushButton("Browse")
        browse_builder.clicked.connect(self._choose_addon_builder)
        builder_row = QHBoxLayout()
        builder_row.addWidget(self.addon_builder_edit, 1)
        builder_row.addWidget(browse_builder)
        form.addRow("Arma AddonBuilder.exe", builder_row)
        self.addon_prefix_edit = QLineEdit(self.settings.addon_prefix)
        form.addRow("PBO virtual prefix", self.addon_prefix_edit)
        self.addon_project_edit = QLineEdit(self.settings.addon_project_root)
        browse_project = QPushButton("Browse")
        browse_project.clicked.connect(self._choose_addon_project)
        project_row = QHBoxLayout()
        project_row.addWidget(self.addon_project_edit, 1)
        project_row.addWidget(browse_project)
        form.addRow("Addon project root (optional)", project_row)
        self.binarize_edit = QLineEdit(self.settings.binarize_executable)
        browse_binarize = QPushButton("Browse")
        browse_binarize.clicked.connect(self._choose_binarize)
        binarize_row = QHBoxLayout()
        binarize_row.addWidget(self.binarize_edit, 1)
        binarize_row.addWidget(browse_binarize)
        form.addRow("Binarize.exe (optional override)", binarize_row)
        self.signing_key_edit = QLineEdit(self.settings.addon_signing_key)
        browse_key = QPushButton("Browse")
        browse_key.clicked.connect(self._choose_signing_key)
        key_row = QHBoxLayout()
        key_row.addWidget(self.signing_key_edit, 1)
        key_row.addWidget(browse_key)
        form.addRow("PBO signing key (optional)", key_row)
        self.pack_only_check = QCheckBox("Pack only — do not binarize")
        self.pack_only_check.setChecked(self.settings.addon_pack_only == "true")
        form.addRow(self.pack_only_check)
        form.addRow(QLabel("Binarization is enabled by default in Addon Builder. Pack-only preserves editable MLOD and skips binarization."))

        self.p3d_addon_edit = QLineEdit(self.settings.p3d_addon_zip)
        browse_p3d_addon = QPushButton("Browse")
        browse_p3d_addon.clicked.connect(self._choose_p3d_addon)
        p3d_addon_row = QHBoxLayout()
        p3d_addon_row.addWidget(self.p3d_addon_edit, 1)
        p3d_addon_row.addWidget(browse_p3d_addon)
        form.addRow("Arma 3 Object Builder ZIP", p3d_addon_row)
        form.addRow(QLabel("Use 1.0 for unchanged units; use 0.01 for centimetres to metres."))
        form.addRow(QLabel("Optional: set the Arma 3 Object Builder add-on ZIP to enable editable MLOD P3D export."))

        form.addRow(QLabel("For Blender 2.79b, use the separate legacy ArmAToolbox 2.7x ZIP and O2Script.exe fields below; do not use the modern A3OB ZIP."))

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

        self.reference_mlod_edit = QLineEdit(self.settings.reference_mlod_path)
        browse_reference = QPushButton("Browse")
        browse_reference.clicked.connect(self._choose_reference_mlod)
        reference_row = QHBoxLayout()
        reference_row.addWidget(self.reference_mlod_edit, 1)
        reference_row.addWidget(browse_reference)
        form.addRow("Reference template MLOD P3D", reference_row)
        self.reference_scaling_combo = QComboBox()
        self.reference_scaling_combo.addItem("Uniform — preserve proportions", "uniform")
        self.reference_scaling_combo.addItem("Exact XYZ — match each dimension", "exact_xyz")
        current_scaling_index = self.reference_scaling_combo.findData(self.settings.reference_scaling_mode)
        self.reference_scaling_combo.setCurrentIndex(max(0, current_scaling_index))
        form.addRow("Reference scaling method", self.reference_scaling_combo)
        form.addRow(QLabel("Uniform scaling preserves proportions. Exact XYZ independently scales each axis to match the reference bounding box and may distort the model. Pivot alignment is applied in either mode. Only editable MLOD P3D is supported; ODOL is not editable."))
        form.addRow(QLabel("Use an existing editable MLOD P3D as the reference template. You can preview model fit and selectively copy its specialized LODs; each copy option defaults OFF."))
        self.reference_lod_checks = {}
        reference_lod_options = [
            ("Geometry LOD (6)", "reference_copy_geometry"),
            ("Fire Geometry (15)", "reference_copy_fire_geometry"),
            ("Memory LOD (9)", "reference_copy_memory"),
            ("Land Contact (3)", "reference_copy_land_contact"),
            ("Roadway (2)", "reference_copy_roadway"),
            ("Paths (4)", "reference_copy_paths"),
            ("Hitpoints (16)", "reference_copy_hitpoints"),
            ("View Geometry (32)", "reference_copy_view_geometry"),
            ("Shadow Volume 0 (10000)", "reference_copy_shadow_volume"),
        ]
        for label, key in reference_lod_options:
            check = QCheckBox("Copy " + label)
            check.setChecked(getattr(self.settings, key) == "true")
            self.reference_lod_checks[key] = check
            form.addRow(check)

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

    def _choose_addon_builder(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose Arma AddonBuilder.exe", "", "Applications (*.exe);;All files (*)")
        if path:
            self.addon_builder_edit.setText(path)

    def _choose_addon_project(self):
        path = QFileDialog.getExistingDirectory(self, "Choose Addon Builder project root")
        if path:
            self.addon_project_edit.setText(path)

    def _choose_binarize(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose Binarize.exe", "", "Applications (*.exe);;All files (*)")
        if path:
            self.binarize_edit.setText(path)

    def _choose_signing_key(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose PBO signing key", "", "BIS private keys (*.biprivatekey);;All files (*)")
        if path:
            self.signing_key_edit.setText(path)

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

    def _choose_p3d_addon(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Arma 3 Object Builder add-on ZIP", "",
            "ZIP archives (*.zip)"
        )
        if path:
            self.p3d_addon_edit.setText(path)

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

    def _choose_reference_mlod(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose reference MLOD P3D", "", "Arma P3D models (*.p3d)"
        )
        if path:
            self.reference_mlod_edit.setText(path)

    def _save_settings(self) -> bool:
        candidate = Settings(
            blender_executable=self.blender_edit.text().strip(),
            output_directory=self.output_edit.text().strip(),
            segmentation_checkpoint=self.checkpoint_edit.text().strip(),
            forward_axis=self.forward_axis_combo.currentText(),
            up_axis=self.up_axis_combo.currentText(),
            scale_factor=self.scale_edit.text().strip(),
            p3d_addon_zip=self.p3d_addon_edit.text().strip(),
            legacy_armatoolbox_zip=self.legacy_armatoolbox_edit.text().strip(),
            o2script_executable=self.o2script_edit.text().strip(),
            geometry_mass_kg=self.geometry_mass_edit.text().strip(),
            fire_geometry_enabled="true" if self.fire_geometry_check.isChecked() else "false",
            memory_points_json=self.memory_points_edit.toPlainText().strip() or "{}",
            reference_mlod_path=self.reference_mlod_edit.text().strip(),
            reference_scaling_mode=str(self.reference_scaling_combo.currentData()),
            reference_copy_geometry="true" if self.reference_lod_checks["reference_copy_geometry"].isChecked() else "false",
            reference_copy_fire_geometry="true" if self.reference_lod_checks["reference_copy_fire_geometry"].isChecked() else "false",
            reference_copy_memory="true" if self.reference_lod_checks["reference_copy_memory"].isChecked() else "false",
            reference_copy_land_contact="true" if self.reference_lod_checks["reference_copy_land_contact"].isChecked() else "false",
            reference_copy_roadway="true" if self.reference_lod_checks["reference_copy_roadway"].isChecked() else "false",
            reference_copy_paths="true" if self.reference_lod_checks["reference_copy_paths"].isChecked() else "false",
            reference_copy_hitpoints="true" if self.reference_lod_checks["reference_copy_hitpoints"].isChecked() else "false",
            reference_copy_view_geometry="true" if self.reference_lod_checks["reference_copy_view_geometry"].isChecked() else "false",
            reference_copy_shadow_volume="true" if self.reference_lod_checks["reference_copy_shadow_volume"].isChecked() else "false",
            shadow_volume_enabled="true" if self.shadow_volume_check.isChecked() else "false",
            arma_config_json=self.arma_config_edit.toPlainText().strip() or '{"asset_type":"generic"}',
            paa_converter_executable=self.paa_converter_edit.text().strip(),
            texture_input_directory=self.texture_directory_edit.text().strip(),
            texture_conversion_enabled="true" if self.texture_conversion_check.isChecked() else "false",
            texture_conversion_recursive="true" if self.texture_recursive_check.isChecked() else "false",
            pbo_build_enabled="true" if self.pbo_build_check.isChecked() else "false",
            addon_builder_executable=self.addon_builder_edit.text().strip(),
            addon_prefix=self.addon_prefix_edit.text().strip(),
            addon_project_root=self.addon_project_edit.text().strip(),
            binarize_executable=self.binarize_edit.text().strip(),
            addon_signing_key=self.signing_key_edit.text().strip(),
            addon_pack_only="true" if self.pack_only_check.isChecked() else "false",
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
        selected_reference_lods = [key for key in ("reference_copy_geometry", "reference_copy_fire_geometry", "reference_copy_memory", "reference_copy_land_contact", "reference_copy_roadway", "reference_copy_paths", "reference_copy_hitpoints", "reference_copy_view_geometry", "reference_copy_shadow_volume") if getattr(candidate, key) == "true"]
        if selected_reference_lods and not candidate.reference_mlod_path:
            QMessageBox.warning(self, "Reference LOD source missing", "Select a reference MLOD P3D before enabling selective LOD copying.")
            return False
        if candidate.reference_copy_memory == "true" and bool(memory_points):
            QMessageBox.warning(self, "Conflicting Memory LOD inputs", "Choose either the copied reference Memory LOD or newly supplied Memory LOD points, not both.")
            return False
        if candidate.reference_mlod_path:
            reference_path = Path(candidate.reference_mlod_path)
            if not reference_path.is_file() or reference_path.suffix.lower() != ".p3d":
                QMessageBox.warning(self, "Invalid reference MLOD", "Select an existing .p3d file, or leave the reference field blank.")
                return False
            try:
                with reference_path.open("rb") as handle:
                    if handle.read(4) != b"MLOD":
                        raise ValueError("not MLOD")
            except (OSError, ValueError):
                QMessageBox.warning(self, "Invalid reference MLOD", "The selected P3D is not an editable MLOD file. ODOL references are not supported.")
                return False
        normalized_prefix = candidate.addon_prefix.replace(chr(92), "/").strip("/")
        if (not normalized_prefix or any(part in {"", ".", ".."} for part in normalized_prefix.split("/"))
                or ":" in normalized_prefix or any(ch in candidate.addon_prefix for ch in ('"', chr(10), chr(13)))):
            QMessageBox.warning(self, "Invalid PBO prefix", "Enter a safe relative virtual addon prefix, such as armaforge/addon.")
            return False
        if candidate.pbo_build_enabled == "true":
            builder = Path(candidate.addon_builder_executable)
            if not builder.is_file() or builder.suffix.lower() != ".exe":
                QMessageBox.warning(self, "Invalid Addon Builder", "Select an existing AddonBuilder.exe, or disable PBO building.")
                return False
            if not (candidate.p3d_addon_zip or (candidate.legacy_armatoolbox_zip and candidate.o2script_executable)):
                QMessageBox.warning(self, "P3D exporter required", "Configure either the modern Arma 3 Object Builder ZIP or both legacy ArmAToolbox 2.7x ZIP and O2Script.exe before enabling PBO building.")
                return False
            normalized_prefix = candidate.addon_prefix.replace(chr(92), "/").strip("/")
            if (not normalized_prefix or any(part in {"", ".", ".."} for part in normalized_prefix.split("/"))
                    or ":" in normalized_prefix or any(ch in candidate.addon_prefix for ch in ('"', chr(10), chr(13)))):
                QMessageBox.warning(self, "Invalid PBO prefix", "Enter a non-empty virtual addon prefix without quotes or newlines.")
                return False
            if candidate.addon_project_root and not Path(candidate.addon_project_root).is_dir():
                QMessageBox.warning(self, "Invalid project root", "The optional Addon Builder project root must be an existing folder.")
                return False
            if candidate.binarize_executable and not Path(candidate.binarize_executable).is_file():
                QMessageBox.warning(self, "Invalid Binarize path", "The configured Binarize.exe does not exist.")
                return False
            if candidate.addon_signing_key and not Path(candidate.addon_signing_key).is_file():
                QMessageBox.warning(self, "Invalid signing key", "The configured .biprivatekey file does not exist.")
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
        if candidate.p3d_addon_zip:
            addon_path = Path(candidate.p3d_addon_zip)
            if not addon_path.is_file() or addon_path.suffix.lower() != ".zip":
                QMessageBox.warning(
                    self, "Invalid P3D add-on",
                    "Select the Arma 3 Object Builder release ZIP, or leave this field blank."
                )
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

    def _preview_reference(self):
        if not self.model_path:
            QMessageBox.warning(self, "Missing input", "Choose an OBJ or FBX file before previewing.")
            return
        if not self._save_settings():
            return
        if not self.settings.blender_executable or not self.settings.p3d_addon_zip or not self.settings.reference_mlod_path:
            QMessageBox.warning(self, "Reference preview unavailable", "Configure Blender, the Object Builder add-on ZIP, and a reference MLOD P3D under External Tools.")
            return
        self.preview_button.setEnabled(False)
        self.run_button.setEnabled(False)
        self.preview_result_label.setText("Starting reference preview...")
        self.log_view.clear()
        self.preview_thread = QThread(self)
        self.preview_worker = PreviewWorker(self.model_path, self.settings)
        self.preview_worker.moveToThread(self.preview_thread)
        self.preview_thread.started.connect(self.preview_worker.run)
        self.preview_worker.log.connect(self._preview_progress)
        self.preview_worker.succeeded.connect(self._preview_success)
        self.preview_worker.failed.connect(self._preview_failure)
        self.preview_worker.succeeded.connect(self.preview_thread.quit)
        self.preview_worker.failed.connect(self.preview_thread.quit)
        self.preview_thread.finished.connect(self._preview_cleanup)
        self.preview_thread.start()

    def _preview_progress(self, message):
        self.preview_result_label.setText(message)
        self.log_view.appendPlainText(message)

    def _preview_success(self, result):
        def dims(key):
            return " × ".join(f"{value:.3f}" for value in result[key])
        self.preview_result_label.setText(
            f"Source: {dims('source_dimensions')} units  |  Reference: {dims('reference_dimensions')} units  |  Predicted: {dims('predicted_dimensions')} m  |  Scale XYZ: {dims('axis_scale_multipliers')}")
        self.log_view.appendPlainText(result["dimension_note"])

    def _preview_failure(self, message):
        self.preview_result_label.setText("Reference fit preview failed.")
        QMessageBox.warning(self, "Reference preview failed", message)

    def _preview_cleanup(self):
        self.preview_button.setEnabled(True)
        self.run_button.setEnabled(True)
        if self.preview_worker:
            self.preview_worker.deleteLater()
        if self.preview_thread:
            self.preview_thread.deleteLater()
        self.preview_worker = self.preview_thread = None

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
        if self.preview_thread and self.preview_thread.isRunning():
            event.ignore()
            return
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
