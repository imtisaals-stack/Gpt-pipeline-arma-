from armaforge.modules.arma_export import export_arma_starters, safe_class_name


def test_safe_class_name():
    assert safe_class_name("9 rifle-model") == "AF_9_rifle_model"


def test_export_creates_files(tmp_path):
    result = export_arma_starters(tmp_path, "sample-model", {"trigger": [1, 2, 3]})
    assert (tmp_path / "config.cpp").is_file()
    assert (tmp_path / "sample_model.rvmat").is_file()
    assert (tmp_path / "memory_points.json").is_file()
    assert "No P3D generation" in result["limitations"]
