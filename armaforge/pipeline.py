from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from armaforge.modules.arma_export import export_arma_starters
from armaforge.modules.blender_stage import extract_mesh
from armaforge.modules.segmentation import build_coordinate_frame, run_segmentation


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
                 log: Callable[[str], None] | None = None) -> dict:
    model, output = Path(model_path), Path(output_directory)
    coordinate_basis = build_coordinate_frame(forward_axis, up_axis)
    output.mkdir(parents=True, exist_ok=True)
    report_path = output / "pipeline_report.json"
    report = {"started_at": datetime.now(timezone.utc).isoformat(),
              "input_model": str(model), "scale_factor": float(scale),
              "status": "running", "stages": {},
              "coordinate_frame": {"forward_axis": forward_axis, "up_axis": up_axis,
                                   "basis_matrix": coordinate_basis.tolist()},
              "limitations": ["No P3D authoring", "Memory points are JSON reference data only",
                              "No PAA conversion or PBO packaging"]}

    def emit(message: str):
        if log:
            log(message)

    try:
        emit("1/3: Blender import and mesh extraction")
        report["stages"]["blender"] = extract_mesh(
            blender_executable, model, output / "mesh_data.npz", scale=scale)

        emit("2/3: Point segmentation")
        segmented = run_segmentation(output / "mesh_data.npz", output, checkpoint,
                                     forward_axis=forward_axis, up_axis=up_axis)
        report["stages"]["segmentation"] = {
            key: value for key, value in segmented.items() if key != "memory_points"}

        emit("3/3: Arma starter-file export")
        report["stages"]["arma_export"] = export_arma_starters(
            output, model.stem, segmented["memory_points"])
        report["status"] = "completed_with_limitations"
        emit("Pipeline finished. Inspect generated files and report.")
        return report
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
            # Preserve the original stage exception rather than masking it.
            if report["status"] != "failed":
                raise
            report["report_write_error"] = str(report_error)
