from __future__ import annotations

import json
from pathlib import Path

import numpy as np

LABELS = ("unassigned", "trigger", "magazine", "bolt", "barrel")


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


def heuristic_fallback_labels(points: np.ndarray) -> np.ndarray:
    """Spatial placeholder labels; not semantic or trained segmentation."""
    p, _, _ = normalize_points(points)
    x, _, z = p.T
    labels = np.zeros(len(p), dtype=np.int64)
    labels[(z > .68) & (x > .35) & (x < .70)] = 1
    labels[(x > .68) & (z < .42)] = 2
    labels[(x > .43) & (x < .68) & (z > .40) & (z < .72)] = 3
    labels[(x < .28) & (z > .30) & (z < .70)] = 4
    return labels


def compute_memory_points(points: np.ndarray, labels: np.ndarray) -> dict[str, list[float]]:
    result = {}
    for index, name in enumerate(LABELS[1:], start=1):
        selected = points[labels == index]
        if len(selected):
            result[name] = selected.mean(axis=0).astype(float).round(6).tolist()
    return result


def _predict_checkpoint(points: np.ndarray, checkpoint: str) -> np.ndarray:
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

    # Only load trusted checkpoints. PyTorch checkpoint files can execute
    # pickle payloads when loaded; never load files from unknown sources.
    payload = torch.load(checkpoint, map_location="cpu", weights_only=True)
    state = payload.get("model_state_dict", payload) if isinstance(payload, dict) else payload
    model = PointNet()
    model.load_state_dict(state)
    model.eval()
    normalized, _, _ = normalize_points(points)
    with torch.no_grad():
        logits = model(torch.from_numpy(normalized))
    return logits.argmax(dim=1).numpy().astype(np.int64)


def run_segmentation(npz_path: str | Path, output_dir: str | Path,
                     checkpoint: str | None = None) -> dict:
    source, output = Path(npz_path), Path(output_dir)
    if not source.is_file():
        raise FileNotFoundError(source)
    output.mkdir(parents=True, exist_ok=True)
    with np.load(source) as archive:
        if "points" not in archive:
            raise ValueError("NPZ file must contain a 'points' array.")
        points = np.asarray(archive["points"], dtype=np.float32)

    if checkpoint:
        labels, method = _predict_checkpoint(points, checkpoint), "pytorch_checkpoint"
    else:
        labels, method = heuristic_fallback_labels(points), "heuristic_fallback"

    label_path = output / "vertex_labels.npy"
    memory_path = output / "memory_points.json"
    np.save(label_path, labels)
    memory = compute_memory_points(points, labels)
    memory_path.write_text(json.dumps(memory, indent=2), encoding="utf-8")
    return {"method": method, "point_count": len(points),
            "label_path": str(label_path), "memory_points_path": str(memory_path),
            "memory_points": memory}
