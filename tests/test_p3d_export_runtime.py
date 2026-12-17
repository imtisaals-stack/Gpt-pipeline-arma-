"""Real P3D exporter test. Requires Blender and the Arma 3 Object Builder add-on ZIP."""
import os
from pathlib import Path

import pytest

from armaforge.modules.p3d_export import export_visual_lod
from armaforge.modules.reference_template import inspect_reference_mlod


BLENDER = os.environ.get("BLENDER_EXECUTABLE")
ADDON_ZIP = os.environ.get("A3OB_ADDON_ZIP")
pytestmark = pytest.mark.skipif(
    not BLENDER or not ADDON_ZIP,
    reason="BLENDER_EXECUTABLE and A3OB_ADDON_ZIP are required",
)


def test_pipeline_exports_and_reimports_visual_lod_mlod(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_tetrahedron.obj"
    output = tmp_path / "triangle.p3d"
    result = export_visual_lod(
        BLENDER, fixture, output, ADDON_ZIP,
        scale=0.01, forward_axis="+Y", up_axis="+Z", timeout=240,
        generate_fire_geometry=True,
        memory_points={"muzzle": [0.0, 0.0, 1.0], "axis": [[0.0, 0.0, 0.0], [0.0, 1.0, 0.0]]},
    )
    assert output.is_file()
    assert output.read_bytes()[:4] == b"MLOD"
    assert result["format"] == "MLOD"
    assert result["lod_count"] == 6
    assert result["metadata"]["lod_types"].count("6") == 1
    assert result["metadata"]["has_geometry_lod"] is True
    assert result["metadata"]["lod_resolutions"] == [0, 0, 0, 1, 2, 4]
    assert result["metadata"]["has_fire_geometry_lod"] is True
    assert result["metadata"]["generated_fire_geometry_lod"]["method"] == "convex hull per disconnected source mesh island"
    assert result["metadata"]["has_memory_lod"] is True
    assert result["metadata"]["generated_memory_lod"]["point_count"] == 3
    assert set(name.lower() for name in result["metadata"]["generated_memory_lod"]["selection_names"]) == {"muzzle", "axis"}
    assert result["metadata"]["generated_geometry_lod"]["component_selection"] == "Component01"
    assert result["metadata"]["generated_geometry_lod"]["mass_layer"] == "a3ob_mass"
    assert result["metadata"]["geometry_lod_round_trip"]["component_selection"].lower() == "component01"
    assert result["metadata"]["geometry_lod_round_trip"]["mass_layer"] == "a3ob_mass"
    assert result["metadata"]["geometry_lod_round_trip"]["minimum_vertex_mass"] >= 0.001
    assert result["metadata"]["geometry_lod_round_trip"]["total_mass_kg"] == pytest.approx(1.0, rel=0.02)
    assert len(result["metadata"]["generated_visual_lods"]) == 3
    assert result["metadata"]["round_trip_validated"] is True
    assert result["metadata"]["scale_factor"] == 0.01
    assert result["metadata"]["coordinate_frame"]["target_forward_axis"] == "+Y"


def test_disconnected_source_islands_become_separate_collision_components(tmp_path):
    fixture = tmp_path / "two_islands.obj"
    fixture.write_text(
        "o two_islands\n"
        "v 0 0 0\n"
        "v 1 0 0\n"
        "v 0 1 0\n"
        "v 0 0 1\n"
        "v 3 0 0\n"
        "v 4 0 0\n"
        "v 3 1 0\n"
        "v 3 0 1\n"
        "f 1 3 2\n"
        "f 1 2 4\n"
        "f 2 3 4\n"
        "f 3 1 4\n"
        "f 5 7 6\n"
        "f 5 6 8\n"
        "f 6 7 8\n"
        "f 7 5 8\n",
        encoding="utf-8",
    )
    result = export_visual_lod(
        BLENDER, fixture, tmp_path / "two_islands.p3d", ADDON_ZIP,
        timeout=240, generate_fire_geometry=True,
    )
    geometry = result["metadata"]["generated_geometry_lod"]
    fire = result["metadata"]["generated_fire_geometry_lod"]
    assert geometry["component_count"] == 2
    assert geometry["component_selections"] == ["Component01", "Component02"]
    assert fire["component_count"] == 2
    assert fire["component_selections"] == ["Component01", "Component02"]
    assert result["metadata"]["round_trip_validated"] is True


def test_optional_shadow_volume_round_trips_as_triangulated_lod(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_tetrahedron.obj"
    result = export_visual_lod(
        BLENDER, fixture, tmp_path / "shadow_volume.p3d", ADDON_ZIP,
        timeout=240, generate_shadow_volume=True,
    )
    shadow = result["metadata"]["generated_shadow_volume_lod"]
    assert shadow["lod"] == "4"
    assert shadow["resolution"] == 0
    assert shadow["arma_lod_code"] == 10000
    assert shadow["vertex_count"] >= 4
    assert result["metadata"]["has_shadow_volume_lod"] is True
    assert result["metadata"]["round_trip_validated"] is True


def test_pipeline_selectively_copies_reference_geometry_fire_and_memory_lods(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_tetrahedron.obj"
    reference_path = tmp_path / "reference.p3d"
    export_visual_lod(
        BLENDER, fixture, reference_path, ADDON_ZIP,
        timeout=240, generate_fire_geometry=True,
        memory_points={"muzzle": [0.0, 0.0, 1.0]},
    )
    reference = inspect_reference_mlod(BLENDER, reference_path, ADDON_ZIP)
    output = tmp_path / "copied_reference_lods.p3d"
    result = export_visual_lod(
        BLENDER, fixture, output, ADDON_ZIP,
        timeout=240, reference_template=reference,
        reference_copy_lods=("6", "15", "9"),
    )
    assert output.read_bytes()[:4] == b"MLOD"
    assert set(item["lod"] for item in result["metadata"]["copied_reference_lods"]) == {"6", "15", "9"}
    assert result["metadata"]["has_geometry_lod"] is True
    assert result["metadata"]["has_fire_geometry_lod"] is True
    assert result["metadata"]["has_memory_lod"] is True
    assert result["metadata"]["generated_geometry_lod"] is None
    assert result["metadata"]["generated_fire_geometry_lod"] is None
    assert result["metadata"]["generated_memory_lod"] is None
    assert result["metadata"]["round_trip_validated"] is True


def test_generated_fire_geometry_can_coexist_with_copied_reference_geometry(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_tetrahedron.obj"
    reference_path = tmp_path / "geometry_reference.p3d"
    export_visual_lod(BLENDER, fixture, reference_path, ADDON_ZIP, timeout=240)
    reference = inspect_reference_mlod(BLENDER, reference_path, ADDON_ZIP)
    output = tmp_path / "copied_geometry_generated_fire.p3d"
    result = export_visual_lod(
        BLENDER, fixture, output, ADDON_ZIP, timeout=240,
        reference_template=reference, reference_copy_lods=("6",),
        generate_fire_geometry=True,
    )
    assert result["metadata"]["has_geometry_lod"] is True
    assert result["metadata"]["generated_geometry_lod"] is None
    assert result["metadata"]["has_fire_geometry_lod"] is True
    assert result["metadata"]["generated_fire_geometry_lod"]["method"] == "convex hull per disconnected source mesh island"
    assert result["metadata"]["round_trip_validated"] is True


def test_reference_shadow_volume_is_copied_by_resolution_not_lod_enum(tmp_path):
    fixture = Path(__file__).parent / "fixtures" / "simple_tetrahedron.obj"
    reference_path = tmp_path / "shadow_reference.p3d"
    export_visual_lod(
        BLENDER, fixture, reference_path, ADDON_ZIP,
        timeout=240, generate_shadow_volume=True,
    )
    reference = inspect_reference_mlod(BLENDER, reference_path, ADDON_ZIP)
    assert any(str(item["lod"]) == "4" and int(item["resolution"]) == 0
               for item in reference["lods"])
    output = tmp_path / "copied_shadow_volume.p3d"
    result = export_visual_lod(
        BLENDER, fixture, output, ADDON_ZIP,
        timeout=240, reference_template=reference,
        reference_copy_lods=("10000",),
    )
    assert result["metadata"]["has_shadow_volume_lod"] is True
    assert result["metadata"]["generated_shadow_volume_lod"] is None
    assert any(item["lod"] == "10000" for item in result["metadata"]["copied_reference_lods"])
    assert result["metadata"]["round_trip_validated"] is True


def test_p3d_material_mapping_assigns_virtual_texture_and_rvmat_paths(tmp_path):
    material_name = "Body"
    fixture = tmp_path / "material_model.obj"
    fixture.write_text(
        "mtllib material_model.mtl\n"
        "o material_model\n"
        "v 0 0 0\n"
        "v 1 0 0\n"
        "v 0 1 0\n"
        "v 0 0 1\n"
        "usemtl Body\n"
        "f 1 3 2\n"
        "f 1 2 4\n"
        "f 2 3 4\n"
        "f 3 1 4\n",
        encoding="utf-8",
    )
    (tmp_path / "material_model.mtl").write_text(
        "newmtl Body\n"
        "Kd 1.0 1.0 1.0\n",
        encoding="utf-8",
    )
    texture_path = "\\custom\\addon\\ArmaForge\\textures\\body_co.paa"
    rvmat_path = "\\custom\\addon\\materials\\body.rvmat"
    result = export_visual_lod(
        BLENDER, fixture, tmp_path / "material_model.p3d", ADDON_ZIP,
        timeout=240,
        p3d_materials={material_name: {"texture": texture_path, "rvmat": rvmat_path}},
    )
    assignments = result["metadata"]["p3d_material_assignments"]
    assert assignments == [{
        "material_name": "Body",
        "texture": texture_path,
        "rvmat": rvmat_path,
    }]
    assert result["metadata"]["p3d_material_assignments_round_trip"] == [{
        "material_name": "Body",
        "texture": texture_path,
        "rvmat": rvmat_path,
        "validated": True,
    }]
