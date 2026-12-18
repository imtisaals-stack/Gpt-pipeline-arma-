from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from armaforge.modules.arma_config import export_arma_config
from armaforge.modules.addon_builder import build_pbo, prepare_addon_source
from armaforge.modules.blender_stage import extract_mesh
from armaforge.modules.p3d_export import export_visual_lod
from armaforge.modules.legacy_p3d_export import export_legacy_p3d
from armaforge.modules.reference_template import inspect_reference_mlod
from armaforge.modules.segmentation import build_coordinate_frame, run_segmentation
from armaforge.modules.texture_conversion import convert_texture_directory


class PipelineCancelled(Exception):
    """Raised when cancellation is requested at a safe stage boundary."""


def _detect_blender_version(blender_executable: str | Path, timeout: int = 30) -> tuple[int, int, int]:
    """Read the actual Blender runtime version without loading project scripts."""
    blender = Path(blender_executable)
    if not blender.is_file():
        raise FileNotFoundError(f"Blender executable not found: {blender}")
    expression = 'import bpy; print("ARMAFORGE_BLENDER_VERSION=%d.%d.%d" % bpy.app.version)'
    command = [str(blender), "--background", "--factory-startup", "-noaudio",
               "--python-expr", expression]
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Blender version detection timed out after {timeout} seconds.") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not start Blender for version detection: {exc}") from exc
    diagnostics = (result.stdout or "") + "\n" + (result.stderr or "")
    match = re.search(r"ARMAFORGE_BLENDER_VERSION=(\d+)\.(\d+)\.(\d+)", diagnostics)
    if result.returncode != 0 or match is None:
        raise RuntimeError(
            "Could not determine the Blender version. Blender exited with code "
            f"{result.returncode}. Output: {diagnostics[-4000:]}"
        )
    return tuple(int(value) for value in match.groups())


def _write_report(path: Path, report: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(json.dumps(report, indent=2), encoding="utf-8")
        temporary.replace(path)
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(f"Could not write pipeline report '{path}': {exc}") from exc


def run_pipeline(model_path: str | Path, blender_executable: str | Path,
                 output_directory: str | Path, scale: float = 1.0,
                 checkpoint: str | None = None,
                 forward_axis: str = "+Y", up_axis: str = "+Z",
                 p3d_addon_zip: str | Path | None = None,
                 geometry_total_mass: float = 1.0,
                 generate_fire_geometry: bool = False,
                 generate_shadow_volume: bool = False,
                 memory_points: dict | None = None,
                 reference_mlod_path: str | Path | None = None,
                 reference_scaling_mode: str = "uniform",
                 reference_copy_lods: tuple[str, ...] = (),
                 arma_config_options: dict | None = None,
                 paa_converter_executable: str | Path | None = None,
                 texture_input_directory: str | Path | None = None,
                 texture_conversion_enabled: bool = False,
                 texture_conversion_recursive: bool = False,
                 pbo_build_enabled: bool = False,
                 addon_builder_executable: str | Path | None = None,
                 addon_prefix: str = "armaforge/addon",
                 addon_project_root: str | Path | None = None,
                 binarize_executable: str | Path | None = None,
                 addon_signing_key: str | Path | None = None,
                 addon_pack_only: bool = False,
                 log: Callable[[str], None] | None = None,
                 progress: Callable[[int], None] | None = None,
                 cancel_check: Callable[[], bool] | None = None,
                 legacy_armatoolbox_zip: str | Path | None = None,
                 o2script_executable: str | Path | None = None) -> dict:
    model, output = Path(model_path), Path(output_directory)
    coordinate_basis = build_coordinate_frame(forward_axis, up_axis)
    if reference_copy_lods and not reference_mlod_path:
        raise ValueError("Selective reference LOD copying requires a reference MLOD P3D path.")
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "pipeline_report.json"
    limitations = [
        "Fire Geometry is optional and generated per disconnected mesh island; connected concavities still need manual hitbox refinement",
        "Shadow Volume is optional and generated as an inset convex hull; verify silhouette and LOD linkage in Object Builder and in-game",
        "Memory LOD is optional and requires user-supplied named point coordinates",
        "Geometry LOD uses an automatically generated convex-hull collision proxy and requires in-game fit review",
        "Generated lower-resolution Visual LODs use Decimate and require manual topology review",
        "Heuristic region labels are not semantic weapon-part recognition",
    ]
    report = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "input_model": str(model),
        "scale_factor": float(scale),
        "status": "running",
        "stages": {},
        "coordinate_frame": {
            "forward_axis": forward_axis,
            "up_axis": up_axis,
            "basis_matrix": coordinate_basis.tolist(),
        },
        "limitations": limitations,
        "reference_lod_copy_selection": list(reference_copy_lods),
    }

    def emit(message: str):
        if log:
            log(message)

    def set_progress(value: int):
        if progress:
            progress(value)

    def check_cancelled():
        if cancel_check and cancel_check():
            raise PipelineCancelled(
                "Cancellation requested. The pipeline stopped after the current stage."
            )

    try:
        blender_version = None
        if p3d_addon_zip or legacy_armatoolbox_zip or o2script_executable:
            blender_version = _detect_blender_version(blender_executable)
            report["blender_version"] = ".".join(str(part) for part in blender_version)
            is_legacy_blender = blender_version < (2, 80, 0)
            if is_legacy_blender and not (legacy_armatoolbox_zip and o2script_executable):
                raise ValueError(
                    f"Blender {report['blender_version']} is a Blender 2.7x runtime. "
                    "The modern Arma 3 Object Builder exporter is incompatible. "
                    "Configure BOTH 'ArmAToolbox Blender 2.7x ZIP' and 'O2Script.exe' "
                    "under External Tools; the modern Object Builder ZIP alone cannot export P3D."
                )
            if not is_legacy_blender and (legacy_armatoolbox_zip or o2script_executable):
                raise ValueError(
                    f"Blender {report['blender_version']} is not a Blender 2.7x runtime. "
                    "The ArmAToolbox legacy exporter is only for Blender 2.7x. "
                    "Clear the legacy paths and configure the modern Object Builder add-on ZIP."
                )
        else:
            is_legacy_blender = False
        set_progress(0)
        check_cancelled()
        emit("1/6: Blender import and mesh extraction")
        report["stages"]["blender"] = extract_mesh(
            blender_executable, model, output / "mesh_data.npz", scale=scale)
        set_progress(20)
        check_cancelled()

        emit("2/6: Coordinate-aware point segmentation")
        segmented = run_segmentation(
            output / "mesh_data.npz", output, checkpoint,
            forward_axis=forward_axis, up_axis=up_axis)
        report["stages"]["segmentation"] = {
            key: value for key, value in segmented.items() if key != "memory_points"}
        set_progress(40)
        check_cancelled()

        config_options_for_export = dict(arma_config_options or {})
        config_options_for_export["addon_prefix"] = addon_prefix

        if is_legacy_blender:
            if not legacy_armatoolbox_zip or not o2script_executable:
                raise ValueError("Blender 2.79b legacy export requires both the ArmAToolbox 2.7x ZIP and O2Script.exe paths.")
            if reference_mlod_path or reference_copy_lods:
                skipped_reference = (
                    "Reference MLOD fitting/copying was requested but is unsupported by the Blender 2.79b "
                    "ArmAToolbox exporter; the reference was ignored and the source model will be exported "
                    "using the configured scale and axis settings. No reference LODs are copied."
                )
                report["limitations"].append(skipped_reference)
                report["reference_mlod"] = {
                    "status": "skipped_unsupported_on_blender_279",
                    "path": str(reference_mlod_path) if reference_mlod_path else None,
                    "requested_copy_lods": list(reference_copy_lods),
                }
                emit("WARNING: " + skipped_reference)
            if generate_fire_geometry or generate_shadow_volume or memory_points:
                raise ValueError("The Blender 2.79b legacy exporter currently supports Visual and Geometry LODs only; disable Fire Geometry, Shadow Volume and Memory LOD inputs.")
            emit("3/6: Blender 2.79b ArmAToolbox/O2Script Visual and Geometry LOD export")
            report["stages"]["p3d_export"] = export_legacy_p3d(
                blender_executable, model, output / f"{model.stem}.p3d",
                legacy_armatoolbox_zip, o2script_executable, scale=scale,
                forward_axis=forward_axis, up_axis=up_axis,
                geometry_total_mass=geometry_total_mass)
            report["limitations"].extend(report["stages"]["p3d_export"]["metadata"].get("limitations", []))
        elif p3d_addon_zip:
            if blender_version is not None and blender_version < (2, 90, 0):
                raise ValueError(
                    f"Blender {report['blender_version']} cannot run the modern A3OB exporter "
                    "(requires Blender 2.90 or newer). Configure the Blender 2.7x ArmAToolbox ZIP and O2Script.exe."
                )
            reference_template = None
            if reference_mlod_path:
                emit("3/6: Inspecting reference MLOD template")
                reference_template = inspect_reference_mlod(
                    blender_executable, reference_mlod_path, p3d_addon_zip)
                report["stages"]["reference_mlod"] = {
                    key: value for key, value in reference_template.items()
                    if key != "lods"
                }
            emit("3/6: Editable MLOD Visual and convex-hull Geometry LOD export")
            report["stages"]["p3d_export"] = export_visual_lod(
                blender_executable, model, output / f"{model.stem}.p3d",
                p3d_addon_zip, scale=scale,
                forward_axis=forward_axis, up_axis=up_axis,
                geometry_total_mass=geometry_total_mass,
                generate_fire_geometry=generate_fire_geometry,
                generate_shadow_volume=generate_shadow_volume,
                memory_points=memory_points,
                reference_template=reference_template,
                reference_scaling_mode=reference_scaling_mode,
                reference_copy_lods=reference_copy_lods,
                p3d_materials=config_options_for_export.get("p3d_materials", {}))
        elif reference_mlod_path:
            raise ValueError("A reference MLOD was selected, but the Arma 3 Object Builder add-on ZIP is not configured.")
        else:
            emit("3/6: P3D export skipped (Arma 3 Object Builder ZIP not configured)")
            report["stages"]["p3d_export"] = {
                "status": "skipped",
                "reason": "Configure the Arma 3 Object Builder add-on ZIP in External Tools.",
            }
            report["limitations"].append("MLOD P3D export skipped because no add-on ZIP was configured.")
        set_progress(60)
        check_cancelled()

        emit("4/6: Arma addon config, model.cfg and material export")
        report["stages"]["arma_export"] = export_arma_config(
            output, model.stem, segmented["memory_points"], config_options_for_export)
        check_cancelled()
        set_progress(80)

        if texture_conversion_enabled:
            if not paa_converter_executable or not texture_input_directory:
                raise ValueError("Texture conversion is enabled, but the converter executable or texture input directory is not configured.")
            emit("5/6: Converting PAA and PNG textures")
            report["stages"]["textures"] = convert_texture_directory(
                paa_converter_executable, texture_input_directory, output / "textures",
                recursive=texture_conversion_recursive, log=emit)
        else:
            report["stages"]["textures"] = {"status": "skipped", "reason": "Texture conversion is disabled."}
        check_cancelled()
        if pbo_build_enabled:
            if not addon_builder_executable:
                raise ValueError("PBO building is enabled, but AddonBuilder.exe is not configured.")
            if "p3d_export" not in report["stages"] or report["stages"]["p3d_export"].get("status") not in {"exported", "exported_with_limitations"}:
                raise ValueError("PBO building requires a successfully exported MLOD P3D. Configure the Object Builder add-on first.")
            emit("6/6: Preparing addon source and building PBO")
            addon_source = prepare_addon_source(
                output, output / f"{model.stem}.p3d", config_options_for_export,
                texture_input_directory, addon_prefix, texture_conversion_recursive)
            if addon_pack_only:
                report["limitations"].append("PBO was packed without binarization; the model remains editable MLOD.")
            package_result = build_pbo(
                addon_builder_executable, addon_source, output / "pbo", addon_prefix,
                project_root=addon_project_root, binarize_executable=binarize_executable,
                signing_key=addon_signing_key, pack_only=addon_pack_only)
            report["stages"]["package"] = package_result
            if package_result.get("stdout"):
                emit("Addon Builder stdout:\\n" + package_result["stdout"])
            if package_result.get("stderr"):
                emit("Addon Builder stderr:\\n" + package_result["stderr"])
            if not addon_pack_only:
                report["limitations"].append(
                    "Addon Builder produced a PBO and requested binarization, but the application cannot independently certify Binarize output; inspect tool logs and test the PBO in Arma 3."
                )
        else:
            report["stages"]["package"] = {"status": "skipped", "reason": "PBO building is disabled."}
            report["limitations"].append("No PBO was built; enable PBO building and configure Arma Addon Builder to package the addon.")
            report["limitations"].append("No ODOL binarization was performed because PBO building is disabled.")
        check_cancelled()
        set_progress(100)
        report["status"] = "completed_with_limitations"
        emit("Pipeline finished. Inspect generated files and the pipeline report.")
        return report
    except PipelineCancelled as exc:
        report["status"] = "cancelled"
        report["error"] = str(exc)
        emit(report["error"])
        raise
    except Exception as exc:
        report["status"] = "failed"
        report["error"] = f"{type(exc).__name__}: {exc}"
        emit(report["error"])
        raise
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        try:
            _write_report(report_path, report)
        except RuntimeError as report_error:
            if report["status"] not in {"failed", "cancelled"}:
                raise
            report["report_write_error"] = str(report_error)
