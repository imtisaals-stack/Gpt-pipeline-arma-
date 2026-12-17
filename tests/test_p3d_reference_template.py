from pathlib import Path

from armaforge.modules.p3d_export import _make_script


def test_reference_template_is_embedded_and_drives_visual_lod_structure(tmp_path):
    model = tmp_path / "source.obj"
    output = tmp_path / "output.p3d"
    addon = tmp_path / "addon.zip"
    template = {
        "format": "MLOD",
        "dimensions": [2.0, 1.0, 3.0],
        "bounds_center": [0.0, 0.0, 0.0],
        "origin": [0.25, 0.0, -0.5],
        "lods": [
            {"lod": "0", "resolution": 1.0, "vertex_count": 100},
            {"lod": "0", "resolution": 2.0, "vertex_count": 50},
            {"lod": "0", "resolution": 4.0, "vertex_count": 20},
            {"lod": "6", "resolution": 0.0, "vertex_count": 12},
        ],
    }
    script = _make_script(
        model, output, addon, [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
        1.0, "+Y", "+Z", reference_template=template,
    )
    assert "reference_template = " + __import__("json").dumps(template) in script
    assert 'reference_scale = target_largest / source_largest' in script
    assert 'reference_translation = target_origin' in script
    assert 'visual_lod_resolutions = [float(item["resolution"]) for item in reference_visual_lods]' in script
    assert '"reference_origin": list(reference_template["origin"])' in script
