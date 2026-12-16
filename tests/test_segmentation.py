import json
import numpy as np
import pytest

from armaforge.modules.segmentation import (compute_memory_points,
    heuristic_fallback_labels, normalize_points, run_segmentation)


def test_normalize_points():
    points = np.array([[1, 2, 3], [3, 4, 5]], dtype=np.float32)
    normalized, minimum, maximum = normalize_points(points)
    assert normalized.shape == (2, 3)
    np.testing.assert_allclose(minimum, [1, 2, 3])
    np.testing.assert_allclose(maximum, [3, 4, 5])
    assert np.isfinite(normalized).all()


@pytest.mark.parametrize("points", [np.empty((0, 3)), np.ones((3, 2)),
                                    np.array([[np.nan, 0, 0]])])
def test_normalize_rejects_invalid_input(points):
    with pytest.raises(ValueError):
        normalize_points(points)


def test_heuristic_labels_are_valid():
    points = np.random.default_rng(4).random((50, 3), dtype=np.float32)
    labels = heuristic_fallback_labels(points)
    assert labels.shape == (50,)
    assert set(labels).issubset(set(range(5)))


def test_memory_points_mean():
    points = np.array([[0, 0, 0], [2, 2, 2]], dtype=np.float32)
    assert compute_memory_points(points, np.array([1, 1]))["trigger"] == [1, 1, 1]


def test_run_segmentation_outputs(tmp_path):
    points = np.random.default_rng(5).random((12, 3), dtype=np.float32)
    source = tmp_path / "mesh.npz"
    np.savez_compressed(source, points=points)
    result = run_segmentation(source, tmp_path)
    assert result["method"] == "heuristic_fallback"
    assert (tmp_path / "vertex_labels.npy").exists()
    assert isinstance(json.loads((tmp_path / "memory_points.json").read_text()), dict)
