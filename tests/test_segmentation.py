import json

import numpy as np
import pytest

from armaforge.modules.segmentation import (
    build_coordinate_frame, compute_memory_points, heuristic_fallback_labels,
    normalize_points, run_segmentation, transform_points_to_frame,
)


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


def test_default_coordinate_frame_is_blender_xyz():
    basis = build_coordinate_frame("+Y", "+Z")
    np.testing.assert_allclose(basis, np.eye(3), atol=1e-7)


def test_coordinate_frame_can_rotate_forward_axis():
    points = np.array([[1, 2, 3], [4, 5, 6]], dtype=np.float32)
    oriented, basis = transform_points_to_frame(points, "+X", "+Z")
    np.testing.assert_allclose(oriented, [[-2, 1, 3], [-5, 4, 6]])
    np.testing.assert_allclose(basis[:, 1], [1, 0, 0])


def test_coordinate_frame_rejects_parallel_axes():
    with pytest.raises(ValueError, match="perpendicular"):
        build_coordinate_frame("+Y", "-Y")


def test_heuristic_labels_are_valid():
    points = np.random.default_rng(4).random((50, 3), dtype=np.float32)
    labels = heuristic_fallback_labels(points)
    assert labels.shape == (50,)
    assert set(labels).issubset(set(range(5)))


def test_heuristic_labels_are_invariant_to_configured_forward_axis():
    canonical = np.random.default_rng(44).random((250, 3), dtype=np.float32)
    rotated_basis = build_coordinate_frame("+X", "+Z")
    rotated_input = canonical @ rotated_basis.T
    expected = heuristic_fallback_labels(canonical, "+Y", "+Z")
    actual = heuristic_fallback_labels(rotated_input, "+X", "+Z")
    np.testing.assert_array_equal(actual, expected)


def test_memory_points_mean():
    points = np.array([[0, 0, 0], [2, 2, 2]], dtype=np.float32)
    assert compute_memory_points(points, np.array([1, 1]))["trigger"] == [1, 1, 1]


def test_memory_points_reject_mismatched_labels():
    points = np.array([[0, 0, 0], [2, 2, 2]], dtype=np.float32)
    with pytest.raises(ValueError, match="one value per point"):
        compute_memory_points(points, np.array([1]))


def test_run_segmentation_outputs_coordinate_metadata(tmp_path):
    points = np.random.default_rng(5).random((120, 3), dtype=np.float32)
    source = tmp_path / "mesh.npz"
    np.savez_compressed(source, points=points)
    result = run_segmentation(source, tmp_path, forward_axis="-Y", up_axis="+Z")
    assert result["method"] == "heuristic_fallback"
    assert (tmp_path / "vertex_labels.npy").exists()
    assert isinstance(json.loads((tmp_path / "memory_points.json").read_text()), dict)
    metadata = json.loads((tmp_path / "segmentation_metadata.json").read_text())
    assert metadata["coordinate_frame"]["forward_axis"] == "-Y"
    assert metadata["coordinate_frame"]["up_axis"] == "+Z"
    assert metadata["label_counts"]["unassigned"] >= 0
    labels = np.load(result["label_path"])
    assert labels.shape == (len(points),)
