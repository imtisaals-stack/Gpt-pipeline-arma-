from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

import numpy as np

LABELS = ("unassigned", "trigger", "magazine", "bolt", "barrel")
AXIS_VECTORS = {
    "+X": np.array([1.0, 0.0, 0.0], dtype=np.float32),
    "-X": np.array([-1.0, 0.0, 0.0], dtype=np.float32),
    "+Y": np.array([0.0, 1.0, 0.0], dtype=np.float32),
    "-Y": np.array([0.0, -1.0, 0.0], dtype=np.float32),
    "+Z": np.array([0.0, 0.0, 1.0], dtype=np.float32),
    "-Z": np.array([0.0, 0.0, -1.0], dtype=np.float32),
}


def normalize_points(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    points = np.asarray(points, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Expected an Nx3 point array.")
    if len(points) == 0:
        raise ValueError("Point array is empty.")
    if not np.isfinite(points).all():
        raise ValueError("Point array contains non-finite values.")
    minimum, maximum = points.min(axis=0), points.max(axis=0)
    extent = maximum - minimum
    extent[extent < 1e-8] = 1.0
    return ((points - minimum) / extent).astype(np.float32), minimum, maximum


def build_coordinate_frame(forward_axis: str = "+Y",
                           up_axis: str = "+Z") -> np.ndarray:
    """Return a right-handed basis with columns (lateral, forward, up).

    The default is Blender's conventional object frame: +X right, +Y forward,
    +Z up. The frame changes only analysis coordinates; source vertices remain
    in their original Blender/world coordinates for exported reference points.
    """
    if forward_axis not in AXIS_VECTORS or up_axis not in AXIS_VECTORS:
        raise ValueError("Axes must be one of +X, -X, +Y, -Y, +Z, or -Z.")
    forward = AXIS_VECTORS[forward_axis]
    up = AXIS_VECTORS[up_axis]
    if abs(float(np.dot(forward, up))) > 1e-6:
        raise ValueError("Forward and up axes must be perpendicular.")
    lateral = np.cross(forward, up)
    basis = np.column_stack((lateral, forward, up)).astype(np.float32)
    if not np.isclose(np.linalg.det(basis), 1.0, atol=1e-6):
        raise ValueError("Selected axes do not form a right-handed coordinate frame.")
    return basis


def transform_points_to_frame(points: np.ndarray, forward_axis: str = "+Y",
                              up_axis: str = "+Z") -> tuple[np.ndarray, np.ndarray]:
    points = np.asarray(points, dtype=np.float32)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise ValueError("Expected a non-empty Nx3 point array.")
    if not np.isfinite(points).all():
        raise ValueError("Point array contains non-finite values.")
    basis = build_coordinate_frame(forward_axis, up_axis)
    return (points @ basis).astype(np.float32), basis


def heuristic_fallback_labels(points: np.ndarray, forward_axis: str = "+Y",
                              up_axis: str = "+Z") -> np.ndarray:
    """Assign coarse spatial regions in a configurable weapon-oriented frame.

    These labels are geometric heuristics, not semantic part recognition.
    """
    oriented, _ = transform_points_to_frame(points, forward_axis, up_axis)
    p, _, _ = normalize_points(oriented)
    lateral, longitudinal, vertical = p.T
    labels = np.zeros(len(p), dtype=np.int64)

    # Front centreline region, then lower mid-body, lower rear/mid region,
    # and upper mid-body. First matching region wins to avoid overlaps.
    masks = (
        ((longitudinal > .62) & (lateral > .20) & (lateral < .80)
         & (vertical > .22) & (vertical < .78), 4),
        ((longitudinal > .34) & (longitudinal < .72)
         & (lateral > .25) & (lateral < .75) & (vertical < .30), 2),
        ((longitudinal > .16) & (longitudinal < .52)
         & (lateral > .22) & (lateral < .78)
         & (vertical > .18) & (vertical < .48), 1),
        ((longitudinal > .28) & (longitudinal < .70)
         & (lateral > .22) & (lateral < .78) & (vertical > .70), 3),
    )
    for mask, label in masks:
        labels[(labels == 0) & mask] = label
    return labels


def compute_memory_points(points: np.ndarray, labels: np.ndarray) -> dict[str, list[float]]:
    points = np.asarray(points, dtype=np.float32)
    labels = np.asarray(labels)
    if points.ndim != 2 or points.shape[1] != 3 or len(points) == 0:
        raise ValueError("Expected a non-empty Nx3 point array.")
    if labels.ndim != 1 or len(labels) != len(points):
        raise ValueError("Labels must contain exactly one value per point.")
    if not np.isfinite(points).all():
        raise ValueError("Point array contains non-finite values.")
    if not np.isin(labels, np.arange(len(LABELS))).all():
        raise ValueError("Labels contain an unknown region index.")
    result = {}
    for index, name in enumerate(LABELS[1:], start=1):
        selected = points[labels == index]
        if len(selected):
            result[name] = selected.mean(axis=0).astype(float).round(6).tolist()
    return result


def _predict_checkpoint(points: np.ndarray, checkpoint: str,
                        forward_axis: str, up_axis: str) -> np.ndarray:
    try:
        import torch
    except ImportError as exc:
        raise RuntimeError("Install PyTorch to use a checkpoint.") from exc

    class PointNet(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.layers = torch.nn.Sequential(
                torch.nn.Linear(3, 64), torch.nn.ReLU(),
                torch.nn.Linear(64, 64), torch.nn.ReLU(),
                torch.nn.Linear(64, len(LABELS)),
            )

        def forward(self, value):
            return self.layers(value)

    checkpoint_path = Path(checkpoint)
    if not checkpoint_path.is_file():
        raise FileNotFoundError(f"Segmentation checkpoint not found: {checkpoint_path}")
    # Only load trusted checkpoints. PyTorch checkpoint files can execute
    # pickle payloads when loaded; never load files from unknown sources.
    payload = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    state = payload.get("model_state_dict", payload) if isinstance(payload, dict) else payload
    model = PointNet()
    model.load_state_dict(state)
    model.eval()
    oriented, _ = transform_points_to_frame(points, forward_axis, up_axis)
    normalized, _, _ = normalize_points(oriented)
    with torch.no_grad():
        logits = model(torch.from_numpy(normalized))
    return logits.argmax(dim=1).numpy().astype(np.int64)


def _atomic_write_json(path: Path, payload: dict) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent,
            prefix=path.name + ".", suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            json.dump(payload, handle, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise


def _atomic_save_labels(path: Path, labels: np.ndarray) -> None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=path.name + ".",
            suffix=".tmp", delete=False
        ) as handle:
            temporary = Path(handle.name)
            np.save(handle, labels)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except OSError:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
        raise


def run_segmentation(npz_path: str | Path, output_dir: str | Path,
                     checkpoint: str | None = None,
                     forward_axis: str = "+Y",
                     up_axis: str = "+Z") -> dict:
    source, output = Path(npz_path), Path(output_dir)
    if not source.is_file():
        raise FileNotFoundError(source)
    output.mkdir(parents=True, exist_ok=True)
    with np.load(source, allow_pickle=False) as archive:
        if "points" not in archive:
            raise ValueError("NPZ file must contain a 'points' array.")
        points = np.asarray(archive["points"], dtype=np.float32)

    oriented, basis = transform_points_to_frame(points, forward_axis, up_axis)
    if checkpoint:
        labels = _predict_checkpoint(points, checkpoint, forward_axis, up_axis)
        method = "pytorch_checkpoint"
    else:
        labels = heuristic_fallback_labels(points, forward_axis, up_axis)
        method = "heuristic_fallback"

    labels = np.asarray(labels, dtype=np.int64)
    if labels.ndim != 1 or len(labels) != len(points):
        raise RuntimeError("Segmentation model returned an invalid label array.")
    if not np.isin(labels, np.arange(len(LABELS))).all():
        raise RuntimeError("Segmentation model returned an unknown label index.")

    label_path = output / "vertex_labels.npy"
    memory_path = output / "memory_points.json"
    metadata_path = output / "segmentation_metadata.json"
    memory = compute_memory_points(points, labels)
    counts = {name: int(np.count_nonzero(labels == index))
              for index, name in enumerate(LABELS)}
    minimum, maximum = oriented.min(axis=0), oriented.max(axis=0)
    frame_metadata = {
        "forward_axis": forward_axis,
        "up_axis": up_axis,
        "basis_columns": ["lateral", "forward", "up"],
        "basis_matrix": basis.tolist(),
    }
    metadata = {
        "method": method,
        "point_count": int(len(points)),
        "source_coordinate_space": "Blender world-space coordinates after imported object transforms",
        "memory_point_coordinate_space": "Original Blender world-space coordinates",
        "coordinate_frame": frame_metadata,
        "oriented_bounds": {"minimum": minimum.tolist(), "maximum": maximum.tolist()},
        "label_counts": counts,
        "label_names": {str(index): name for index, name in enumerate(LABELS)},
        "warning": "Heuristic labels are spatial regions, not semantic part recognition.",
    }

    _atomic_save_labels(label_path, labels)
    _atomic_write_json(memory_path, memory)
    _atomic_write_json(metadata_path, metadata)
    return {
        "method": method,
        "point_count": len(points),
        "label_path": str(label_path),
        "memory_points_path": str(memory_path),
        "metadata_path": str(metadata_path),
        "coordinate_frame": frame_metadata,
        "label_counts": counts,
        "memory_points": memory,
    }
