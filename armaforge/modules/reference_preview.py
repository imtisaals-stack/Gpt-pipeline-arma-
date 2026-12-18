from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np

from armaforge.modules.blender_stage import extract_mesh
from armaforge.modules.reference_template import inspect_reference_mlod
from armaforge.modules.segmentation import build_coordinate_frame


def preview_reference_fit(blender_executable: str | Path, model_path: str | Path,
                          reference_mlod_path: str | Path, addon_zip: str | Path,
                          scale: float = 1.0, forward_axis: str = "+Y",
                          up_axis: str = "+Z", scaling_mode: str = "uniform",
                          log=None) -> dict:
    if scaling_mode not in {"uniform", "exact_xyz"}:
        raise ValueError("Reference scaling mode must be uniform or exact_xyz.")
    basis = build_coordinate_frame(forward_axis, up_axis)
    if log:
        log("Step 1/2: Inspecting the reference P3D and reading its LOD bounds.")
    reference = inspect_reference_mlod(
        blender_executable, reference_mlod_path, addon_zip, log=log)
    with tempfile.TemporaryDirectory(prefix="armaforge_preview_") as temp:
        mesh_path = Path(temp) / "source.npz"
        if log:
            log("Step 2/2: Importing the OBJ/FBX source model and extracting its vertices.")
        extract_mesh(blender_executable, model_path, mesh_path, scale=scale, log=log)
        with np.load(mesh_path, allow_pickle=False) as archive:
            points = np.asarray(archive["points"], dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise RuntimeError("Source model did not produce a valid point cloud for preview.")
    if log:
        log("Both models were inspected. Calculating dimensions and reference fit.")
    canonical = (basis.T @ points.T).T
    source_min = canonical.min(axis=0)
    source_max = canonical.max(axis=0)
    source_dimensions = source_max - source_min
    target_dimensions = np.asarray(reference["dimensions"], dtype=np.float64)
    if np.any(source_dimensions <= 1e-9) or np.any(target_dimensions <= 1e-9):
        raise ValueError("Cannot preview reference fit because source or reference has a zero-extent axis.")
    if scaling_mode == "uniform":
        uniform = float(target_dimensions.max() / source_dimensions.max())
        factors = np.array([uniform, uniform, uniform])
    else:
        uniform = None
        factors = target_dimensions / source_dimensions
    predicted = source_dimensions * factors
    return {
        "scaling_mode": scaling_mode,
        "source_dimensions": [float(x) for x in source_dimensions],
        "reference_dimensions": [float(x) for x in target_dimensions],
        "predicted_dimensions": [float(x) for x in predicted],
        "axis_scale_multipliers": [float(x) for x in factors],
        "uniform_scale_multiplier": uniform,
        "reference_origin": reference["origin"],
        "reference_path": str(reference_mlod_path),
        "dimension_note": "Exact XYZ matches all three bounds but can distort proportions." if scaling_mode == "exact_xyz" else "Uniform preserves proportions and matches only the largest reference dimension."
    }
