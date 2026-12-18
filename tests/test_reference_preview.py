import numpy as np

from armaforge.modules import reference_preview


def test_preview_reference_fit_reports_uniform_and_exact_xyz_dimensions(tmp_path, monkeypatch):
    def fake_extract(blender, model, destination, scale=1.0, log=None):
        np.savez(destination, points=np.array([[0, 0, 0], [2, 1, 1]], dtype=np.float32))
        return {"npz_path": str(destination)}

    monkeypatch.setattr(reference_preview, "extract_mesh", fake_extract)
    monkeypatch.setattr(reference_preview, "inspect_reference_mlod", lambda *args, **kwargs: {
        "dimensions": [4.0, 3.0, 2.0], "origin": [1.0, 2.0, 3.0]
    })
    uniform = reference_preview.preview_reference_fit(
        "blender.exe", "source.obj", "reference.p3d", "addon.zip",
        scaling_mode="uniform")
    exact = reference_preview.preview_reference_fit(
        "blender.exe", "source.obj", "reference.p3d", "addon.zip",
        scaling_mode="exact_xyz")
    assert uniform["source_dimensions"] == [2.0, 1.0, 1.0]
    assert uniform["predicted_dimensions"] == [4.0, 2.0, 2.0]
    assert exact["predicted_dimensions"] == [4.0, 3.0, 2.0]
    assert exact["axis_scale_multipliers"] == [2.0, 3.0, 2.0]
