from __future__ import annotations

import json
import math
import subprocess
import tempfile
from pathlib import Path

from armaforge.modules.segmentation import build_coordinate_frame


P3D_EXPORT_SCRIPT = r'''
import bpy
import bmesh
import json
import math
import sys
import traceback
from mathutils import Matrix, Vector

model_path = __MODEL_PATH__
output_path = __OUTPUT_PATH__
error_path = output_path + ".error.txt"
addon_zip = __ADDON_ZIP__
scale_factor = __SCALE_FACTOR__
visual_lod_ratios = __VISUAL_LOD_RATIOS__
visual_lod_resolutions = __VISUAL_LOD_RESOLUTIONS__
geometry_total_mass = __GEOMETRY_TOTAL_MASS__
generate_fire_geometry = __GENERATE_FIRE_GEOMETRY__
memory_points = __MEMORY_POINTS__
reference_template = __REFERENCE_TEMPLATE__
reference_scaling_mode = __REFERENCE_SCALING_MODE__
reference_copy_lods = __REFERENCE_COPY_LODS__
generate_shadow_volume = __GENERATE_SHADOW_VOLUME__
p3d_materials = __P3D_MATERIALS__

def _armaforge_exception_hook(exc_type, exc_value, exc_tb):
    try:
        with open(error_path, "w") as handle:
            traceback.print_exception(exc_type, exc_value, exc_tb, file=handle)
    except Exception:
        pass
    sys.__excepthook__(exc_type, exc_value, exc_tb)

sys.excepthook = _armaforge_exception_hook
if reference_template is not None:
    reference_visual_lods = sorted(
        [item for item in reference_template["lods"] if str(item["lod"]) == "0" and float(item["resolution"]) < 10000],
        key=lambda item: float(item["resolution"]),
    )
    if reference_visual_lods:
        visual_lod_resolutions = [float(item["resolution"]) for item in reference_visual_lods]
        base_vertices = max(1, int(reference_visual_lods[0]["vertex_count"]))
        visual_lod_ratios = [
            max(0.05, min(0.95, float(item["vertex_count"]) / base_vertices))
            for item in reference_visual_lods[1:]
        ]
basis = Matrix(__BASIS_MATRIX__).transposed()

# The current Arma 3 Object Builder add-on declares Blender 2.90 as its
# minimum supported version. Fail before attempting installation on 2.79b;
# the legacy ArmAToolbox/O2Script adapter is a separate integration.
if bpy.app.version < (2, 90, 0):
    raise RuntimeError(
        "P3D export is not available with Blender 2.79b in this build. "
        "The configured Arma 3 Object Builder add-on requires Blender 2.90+. "
        "A Blender 2.79-compatible ArmAToolbox/O2Script exporter adapter is required."
    )

install_result = bpy.ops.preferences.addon_install(filepath=addon_zip, overwrite=True)
if 'FINISHED' not in install_result:
    raise RuntimeError("Could not install Arma 3 Object Builder add-on: " + str(install_result))

enable_result = bpy.ops.preferences.addon_enable(module="Arma3ObjectBuilder")
if 'FINISHED' not in enable_result:
    raise RuntimeError("Could not enable Arma 3 Object Builder add-on: " + str(enable_result))

import Arma3ObjectBuilder

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)

extension = model_path.rsplit(".", 1)[-1].lower()
if extension == "obj":
    if hasattr(bpy.ops.wm, "obj_import"):
        bpy.ops.wm.obj_import(filepath=model_path)
    elif hasattr(bpy.ops.import_scene, "obj"):
        bpy.ops.import_scene.obj(filepath=model_path)
    else:
        raise RuntimeError("This Blender build has no OBJ import operator.")
elif extension == "fbx":
    if not hasattr(bpy.ops.import_scene, "fbx"):
        raise RuntimeError("This Blender build has no FBX import operator.")
    bpy.ops.import_scene.fbx(filepath=model_path)
else:
    raise RuntimeError("Only OBJ and FBX inputs are supported.")

mesh_objects = [obj for obj in bpy.context.scene.objects if obj.type == "MESH"]
if not mesh_objects:
    raise RuntimeError("No mesh objects were imported; cannot create a visual LOD.")

bpy.ops.object.select_all(action="DESELECT")
for obj in mesh_objects:
    obj.select_set(True)
active = mesh_objects[0]
bpy.context.view_layer.objects.active = active
if len(mesh_objects) > 1:
    bpy.ops.object.join()

active.name = "VisualLOD"
active.data.name = "VisualLODMesh"
active.parent = None

# Apply explicit Arma texture/RVMAT paths to imported Blender material slots.
material_assignments = []
available_material_names = {material.name for material in active.data.materials if material}
missing_material_names = sorted(set(p3d_materials) - available_material_names)
if missing_material_names:
    raise RuntimeError(
        "P3D material mappings refer to source materials that were not imported: "
        + ", ".join(missing_material_names)
    )
for material in active.data.materials:
    if not material or material.name not in p3d_materials:
        continue
    mapping = p3d_materials[material.name]
    material_props = material.a3ob_properties_material
    material_props.texture_type = "TEX"
    material_props.texture_path = mapping["texture"]
    material_props.material_path = mapping["rvmat"]
    material_assignments.append({
        "material_name": material.name,
        "texture": mapping["texture"],
        "rvmat": mapping["rvmat"],
    })

# Bake imported object transforms first so the P3D LOD origin remains at
# the model origin. Then map the selected source axes to canonical +Y forward,
# +Z up and apply the user-selected unit scale.
bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
for vertex in active.data.vertices:
    vertex.co = (basis @ vertex.co) * scale_factor
active.data.update()

# Uniformly fit the source model to the reference's largest dimension and
# align bounding-box centres. This preserves proportions rather than distorting axes.
reference_alignment = None
reference_scale = 1.0
reference_axis_scales = Vector((1.0, 1.0, 1.0))
reference_translation = Vector((0.0, 0.0, 0.0))
if reference_template is not None:
    target_dimensions = Vector(reference_template["dimensions"])
    target_origin = Vector(reference_template["origin"])
    source_points = [vertex.co.copy() for vertex in active.data.vertices]
    source_min = Vector([min(point[i] for point in source_points) for i in range(3)])
    source_max = Vector([max(point[i] for point in source_points) for i in range(3)])
    source_dimensions = source_max - source_min
    if any(value <= 1e-9 for value in source_dimensions) or any(value <= 1e-9 for value in target_dimensions):
        raise RuntimeError("Cannot match reference dimensions: source or reference has a zero-extent axis.")
    if reference_scaling_mode == "uniform":
        reference_scale = max(target_dimensions) / max(source_dimensions)
        reference_axis_scales = Vector((reference_scale, reference_scale, reference_scale))
        scaling_description = "uniform fit by largest bounding-box dimension; proportions preserved"
    elif reference_scaling_mode == "exact_xyz":
        reference_axis_scales = Vector(tuple(target_dimensions[i] / source_dimensions[i] for i in range(3)))
        scaling_description = "independent X/Y/Z fit; source proportions may be distorted"
    else:
        raise RuntimeError("Unsupported reference scaling mode: " + str(reference_scaling_mode))
    reference_translation = target_origin
    for vertex in active.data.vertices:
        vertex.co = Vector(tuple(vertex.co[i] * reference_axis_scales[i] for i in range(3))) + reference_translation
    active.data.update()
    reference_alignment = {
        "mode": reference_scaling_mode,
        "method": scaling_description,
        "reference_dimensions": list(reference_template["dimensions"]),
        "source_dimensions_before_match": [float(value) for value in source_dimensions],
        "matched_source_dimensions": [float(value * reference_axis_scales[i]) for i, value in enumerate(source_dimensions)],
        "reference_bounds_center": list(reference_template["bounds_center"]),
        "reference_origin": list(reference_template["origin"]),
        "axis_scale_multipliers": [float(value) for value in reference_axis_scales],
        "uniform_scale_multiplier": float(reference_scale) if reference_scaling_mode == "uniform" else None,
        "translation": [float(value) for value in reference_translation],
        "dimension_match_note": "Exact XYZ mode matches all three bounding-box dimensions; uniform mode matches the largest dimension only.",
    }

lod_props = active.a3ob_properties_object
lod_props.is_a3_lod = True
lod_props.lod = "0"
lod_props.resolution = int(round(visual_lod_resolutions[0])) if visual_lod_resolutions else 1

vertex_count = len(active.data.vertices)
polygon_count = len(active.data.polygons)
if vertex_count == 0 or polygon_count == 0:
    raise RuntimeError("The imported visual LOD has no usable vertices or faces.")

# Generate additional visual-resolution LODs from independent mesh copies.
# Decimate provides a starting point; each LOD still needs manual review.
lod_objects = [active]
for lod_index, ratio in enumerate(visual_lod_ratios, start=1):
    lod_object = active.copy()
    lod_object.data = active.data.copy()
    lod_object.name = "VisualLOD_%d" % lod_index
    lod_object.data.name = "VisualLODMesh_%d" % lod_index
    bpy.context.collection.objects.link(lod_object)

    decimate = lod_object.modifiers.new("ArmaForge_Decimate", "DECIMATE")
    decimate.decimate_type = "COLLAPSE"
    decimate.ratio = float(ratio)

    bpy.ops.object.select_all(action="DESELECT")
    lod_object.select_set(True)
    bpy.context.view_layer.objects.active = lod_object
    bpy.ops.object.modifier_apply(modifier=decimate.name)

    lod_props = lod_object.a3ob_properties_object
    lod_props.is_a3_lod = True
    lod_props.lod = "0"
    lod_props.resolution = int(round(visual_lod_resolutions[lod_index])) if lod_index < len(visual_lod_resolutions) else 2 ** lod_index
    lod_objects.append(lod_object)


# Selectively copy specialized LODs from the reference MLOD.
copied_reference_lods = []
if reference_copy_lods:
    if reference_template is None:
        raise RuntimeError("Reference LOD copying requires a reference MLOD template.")
    if "9" in reference_copy_lods and memory_points:
        raise RuntimeError("Choose either copied reference Memory LOD or newly supplied Memory LOD points, not both.")
    objects_before_reference = {obj.as_pointer() for obj in bpy.context.scene.objects}
    reference_import_result = bpy.ops.a3ob.import_p3d(filepath=reference_template["reference_path"])
    if 'FINISHED' not in reference_import_result:
        raise RuntimeError("Could not import reference MLOD for selective LOD copying.")
    imported_reference_objects = [
        obj for obj in bpy.context.scene.objects
        if obj.as_pointer() not in objects_before_reference
        and obj.type == "MESH"
        and obj.a3ob_properties_object.is_a3_lod
    ]
    if not imported_reference_objects:
        raise RuntimeError("Reference import produced no additional LOD objects.")
    for lod_id in reference_copy_lods:
        if lod_id in {"10000", "10010", "11000", "11010"}:
            matches = [obj for obj in imported_reference_objects
                       if str(obj.a3ob_properties_object.lod) == "4"
                       and int(obj.a3ob_properties_object.resolution) == int(lod_id) - 10000]
        else:
            matches = [obj for obj in imported_reference_objects
                       if str(obj.a3ob_properties_object.lod) == lod_id]
        if not matches:
            raise RuntimeError("Requested reference LOD is missing: " + lod_id)
        for reference_object in matches:
            duplicate = reference_object.copy()
            duplicate.data = reference_object.data.copy()
            duplicate.name = "ReferenceCopy_%s_%s" % (lod_id, reference_object.name)
            duplicate.data.name = duplicate.name + "_Mesh"
            bpy.context.collection.objects.link(duplicate)
            copied_reference_lods.append({
                "lod": lod_id,
                "resolution": int(round(reference_object.a3ob_properties_object.resolution)),
                "vertex_count": len(duplicate.data.vertices),
                "polygon_count": len(duplicate.data.polygons),
                "selection_names": [group.name for group in duplicate.vertex_groups],
            })
    for reference_object in imported_reference_objects:
        bpy.data.objects.remove(reference_object, do_unlink=True)

# Build collision LODs from disconnected source mesh islands. Each loose island
# becomes its own convex component, avoiding one giant hull that fills gaps
# between separately modeled parts. Connected concave islands still need review.
def build_component_hulls(source_object, object_name, mesh_name, lod_type,
                          component_prefix="Component", shrink_factor=1.0, resolution=0):
    result = source_object.copy()
    result.data = source_object.data.copy()
    result.name = object_name
    result.data.name = mesh_name
    bpy.context.collection.objects.link(result)
    for modifier in list(result.modifiers):
        result.modifiers.remove(modifier)
    for group in list(result.vertex_groups):
        result.vertex_groups.remove(group)

    bpy.ops.object.select_all(action="DESELECT")
    result.select_set(True)
    bpy.context.view_layer.objects.active = result
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.separate(type="LOOSE")
    bpy.ops.object.mode_set(mode="OBJECT")
    parts = [obj for obj in bpy.context.selected_objects if obj.type == "MESH"]
    if not parts:
        parts = [result]

    for index, part in enumerate(parts, start=1):
        bpy.ops.object.select_all(action="DESELECT")
        part.select_set(True)
        bpy.context.view_layer.objects.active = part
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.mesh.convex_hull()
        bpy.ops.mesh.quads_convert_to_tris()
        bpy.ops.object.mode_set(mode="OBJECT")
        if len(part.data.vertices) < 4 or len(part.data.polygons) < 4:
            raise RuntimeError(
                "%s component %d is not a closed 3D volume; source island is degenerate."
                % (object_name, index)
            )
        if shrink_factor != 1.0:
            center = sum((vertex.co for vertex in part.data.vertices), Vector()) / len(part.data.vertices)
            for vertex in part.data.vertices:
                vertex.co = center + (vertex.co - center) * shrink_factor
            part.data.update()
        if component_prefix:
            component = part.vertex_groups.new(name="%s%02d" % (component_prefix, index))
            component.add([vertex.index for vertex in part.data.vertices], 1.0, "REPLACE")
        if str(lod_type) == "4":
            # Shadow Volume meshes must not carry textured material assignments.
            part.data.materials.clear()
            for polygon in part.data.polygons:
                polygon.material_index = 0
            for edge in part.data.edges:
                edge.use_edge_sharp = True

    bpy.ops.object.select_all(action="DESELECT")
    for part in parts:
        part.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    if len(parts) > 1:
        bpy.ops.object.join()
    result = bpy.context.view_layer.objects.active
    result.name = object_name
    result.data.name = mesh_name
    props = result.a3ob_properties_object
    props.is_a3_lod = True
    props.lod = str(lod_type)
    props.resolution = int(resolution)
    return result, len(parts)


# Geometry LOD: disconnected islands become separate convex components with
# Component01, Component02, ... selections and mass distributed over all vertices.
geometry = None
geometry_component_count = 0
mass_per_vertex = None
if "6" not in reference_copy_lods:
    geometry, geometry_component_count = build_component_hulls(
        active, "GeometryLOD", "GeometryLODMesh", "6"
    )
    bm = bmesh.new()
    try:
        bm.from_mesh(geometry.data)
        mass_layer = bm.verts.layers.float.get("a3ob_mass")
        if mass_layer is None:
            mass_layer = bm.verts.layers.float.new("a3ob_mass")
        mass_per_vertex = geometry_total_mass / len(bm.verts)
        for vertex in bm.verts:
            vertex[mass_layer] = mass_per_vertex
        if abs(bm.calc_volume(signed=True)) <= 1e-9:
            raise RuntimeError("Geometry LOD has zero total volume; source mesh is degenerate.")
        if any(not edge.is_manifold for edge in bm.edges):
            raise RuntimeError("Geometry LOD contains a non-manifold collision component.")
        if any(vertex[mass_layer] < 0.001 for vertex in bm.verts):
            raise RuntimeError("Geometry LOD contains vertices without valid mass.")
        bm.to_mesh(geometry.data)
        geometry.data.update()
    finally:
        bm.free()


# Optional Fire Geometry uses the same disconnected-component treatment.
fire_geometry = None
fire_component_count = 0
generate_fire_geometry = bool(generate_fire_geometry and "15" not in reference_copy_lods)
if generate_fire_geometry:
    fire_geometry, fire_component_count = build_component_hulls(
        active, "FireGeometryLOD", "FireGeometryLODMesh", "15"
    )

# Optional Shadow Volume: Arma 3 uses resolution 10000 for ShadowVolume 0.
# A slightly inset, triangulated convex hull is a conservative starting point.
shadow_volume = None
if generate_shadow_volume and "10000" not in reference_copy_lods:
    shadow_volume, _ = build_component_hulls(
        active, "ShadowVolumeLOD", "ShadowVolumeLODMesh", "4",
        component_prefix=None, shrink_factor=0.99, resolution=0
    )

# Optional Memory LOD: each key is an Arma selection name. Values are one
# coordinate [x,y,z] or a list of coordinates for axes / multi-point markers.
memory_object = None
memory_groups = []
if memory_points and "9" not in reference_copy_lods:
    memory_vertices = []
    for point_name, point_list in memory_points.items():
        indices = []
        for point in point_list:
            indices.append(len(memory_vertices))
            memory_coordinate = (basis @ Vector(point)) * scale_factor
            if reference_template is not None:
                memory_coordinate = Vector(tuple(memory_coordinate[i] * reference_axis_scales[i] for i in range(3))) + reference_translation
            memory_vertices.append(memory_coordinate)
        memory_groups.append((point_name, indices))

    memory_mesh = bpy.data.meshes.new("MemoryLODMesh")
    memory_mesh.from_pydata(memory_vertices, [], [])
    memory_mesh.update()
    memory_object = bpy.data.objects.new("MemoryLOD", memory_mesh)
    bpy.context.collection.objects.link(memory_object)
    memory_props = memory_object.a3ob_properties_object
    memory_props.is_a3_lod = True
    memory_props.lod = "9"
    memory_props.resolution = 0
    for point_name, indices in memory_groups:
        group = memory_object.vertex_groups.new(name=point_name)
        group.add(indices, 1.0, "REPLACE")

# Capture generated LOD metadata before the round-trip import replaces the
# scene objects. Blender invalidates references to deleted Object datablocks.
generated_visual_lods = [
    {
        "resolution": int(obj.a3ob_properties_object.resolution),
        "vertex_count": len(obj.data.vertices),
        "polygon_count": len(obj.data.polygons),
    }
    for obj in lod_objects
]
generated_geometry_lod = None
if geometry is not None:
    generated_geometry_lod = {
        "vertex_count": len(geometry.data.vertices),
        "polygon_count": len(geometry.data.polygons),
        "component_selection": "Component01",
        "component_count": geometry_component_count,
        "component_selections": ["Component%02d" % (index + 1) for index in range(geometry_component_count)],
        "mass_layer": "a3ob_mass",
        "total_mass_kg": geometry_total_mass,
        "mass_per_vertex": mass_per_vertex,
    }
generated_fire_geometry = None
if fire_geometry is not None:
    generated_fire_geometry = {
        "lod": "15",
        "vertex_count": len(fire_geometry.data.vertices),
        "polygon_count": len(fire_geometry.data.polygons),
        "component_selection": "Component01",
        "component_count": fire_component_count,
        "component_selections": ["Component%02d" % (index + 1) for index in range(fire_component_count)],
        "method": "convex hull per disconnected source mesh island",
    }
generated_shadow_volume = None
if shadow_volume is not None:
    generated_shadow_volume = {
        "lod": "4",
        "resolution": 0,
        "arma_lod_code": 10000,
        "vertex_count": len(shadow_volume.data.vertices),
        "polygon_count": len(shadow_volume.data.polygons),
        "method": "triangulated, sharp-edged convex hull inset to 99% of source component size",
    }
generated_memory_lod = None
if memory_object is not None:
    generated_memory_lod = {
        "lod": "9",
        "point_count": len(memory_object.data.vertices),
        "selection_names": [name for name, _ in memory_groups],
        "selection_count": len(memory_groups),
    }

export_result = bpy.ops.a3ob.export_p3d(
    filepath=output_path,
    validate_meshes=True,
    apply_transforms=True,
    apply_modifiers=True,
    sort_sections=True,
    generate_components=True,
    validate_lods=False,
    relative_paths=not bool(p3d_materials),
)
if 'FINISHED' not in export_result:
    raise RuntimeError("P3D export operator did not finish: " + str(export_result))

with open(output_path, "rb") as handle:
    signature = handle.read(4)
if signature != b"MLOD":
    raise RuntimeError("P3D exporter did not create an editable MLOD file.")

bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
import_result = bpy.ops.a3ob.import_p3d(filepath=output_path)
if 'FINISHED' not in import_result:
    raise RuntimeError("P3D re-import operator did not finish: " + str(import_result))

imported_lods = [
    obj for obj in bpy.context.scene.objects
    if obj.type == "MESH" and obj.a3ob_properties_object.is_a3_lod
]
if not imported_lods:
    raise RuntimeError("The exported P3D could not be re-imported as a LOD.")

material_assignments_round_trip = []
if p3d_materials:
    imported_visual = next(
        (obj for obj in imported_lods
         if str(obj.a3ob_properties_object.lod) == "0"
         and int(obj.a3ob_properties_object.resolution) == int(round(visual_lod_resolutions[0]))),
        None,
    )
    if imported_visual is None:
        raise RuntimeError("Visual LOD is missing while validating P3D material assignments.")
    imported_material_pairs = set()
    for material in imported_visual.data.materials:
        material_props = material.a3ob_properties_material
        pair = (
            material_props.texture_path.replace("/", chr(92)).lower(),
            material_props.material_path.replace("/", chr(92)).lower(),
        )
        imported_material_pairs.add(pair)
    for material_name, mapping in p3d_materials.items():
        expected_pair = (mapping["texture"].lower(), mapping["rvmat"].lower())
        if expected_pair not in imported_material_pairs:
            raise RuntimeError(
                "P3D material assignment did not survive export/re-import for source material: "
                + material_name
            )
        material_assignments_round_trip.append({
            "material_name": material_name,
            "texture": mapping["texture"],
            "rvmat": mapping["rvmat"],
            "validated": True,
        })

imported_geometry = next(
    (obj for obj in imported_lods if str(obj.a3ob_properties_object.lod) == "6"),
    None,
)
if imported_geometry is None:
    raise RuntimeError("Geometry LOD is missing after P3D re-import.")


imported_fire = next(
    (obj for obj in imported_lods if str(obj.a3ob_properties_object.lod) == "15"),
    None,
)
imported_shadow_volume = next(
    (obj for obj in imported_lods if str(obj.a3ob_properties_object.lod) == "4"
     and int(obj.a3ob_properties_object.resolution) == 0),
    None,
)
if generate_shadow_volume and imported_shadow_volume is None:
    raise RuntimeError("Shadow Volume LOD is missing after P3D re-import.")
if imported_shadow_volume is not None:
    if not imported_shadow_volume.data.polygons:
        raise RuntimeError("Shadow Volume LOD has no faces after P3D re-import.")
    if any(len(polygon.vertices) != 3 for polygon in imported_shadow_volume.data.polygons):
        raise RuntimeError("Shadow Volume LOD is not triangulated after P3D re-import.")
    shadow_material_assignments = []
    for material in imported_shadow_volume.data.materials:
        material_props = material.a3ob_properties_material
        if (material_props.texture_path.strip() or material_props.material_path.strip()
                or (material_props.texture_type == "CUSTOM" and material_props.color_raw.strip())):
            shadow_material_assignments.append(material.name)
    if shadow_material_assignments:
        raise RuntimeError(
            "Shadow Volume LOD contains textured/material assignments: "
            + ", ".join(shadow_material_assignments)
        )
if (generate_fire_geometry or "15" in reference_copy_lods) and imported_fire is None:
    raise RuntimeError("Fire Geometry LOD is missing after P3D re-import.")
if imported_fire is not None and not any(
    group.name.lower() == "component01" for group in imported_fire.vertex_groups
):
    raise RuntimeError("Fire Geometry LOD lost its Component01 selection.")

imported_memory = next(
    (obj for obj in imported_lods if str(obj.a3ob_properties_object.lod) == "9"),
    None,
)
if (memory_points or "9" in reference_copy_lods) and imported_memory is None:
    raise RuntimeError("Memory LOD is missing after P3D re-import.")
if imported_memory is not None:
    if len(imported_memory.data.edges) or len(imported_memory.data.polygons):
        raise RuntimeError("Memory LOD is not a point cloud after P3D re-import.")
    imported_memory_names = {group.name.lower() for group in imported_memory.vertex_groups}
    expected_memory_names = list(memory_points)
    if "9" in reference_copy_lods:
        expected_memory_names = [name for lod in reference_template["lods"] if str(lod["lod"]) == "9" for name in lod["selection_names"]]
    missing_memory_names = [name for name in expected_memory_names if name.lower() not in imported_memory_names]
    if missing_memory_names:
        raise RuntimeError("Memory LOD lost selections: " + ", ".join(missing_memory_names))

component_group = next(
    (group for group in imported_geometry.vertex_groups if group.name.lower() == "component01"),
    None,
)
if component_group is None:
    raise RuntimeError("Geometry LOD lost its Component01 selection during export.")

mass_check = bmesh.new()
try:
    mass_check.from_mesh(imported_geometry.data)
    imported_mass_layer = mass_check.verts.layers.float.get("a3ob_mass")
    if imported_mass_layer is None:
        raise RuntimeError("Geometry LOD lost its a3ob_mass data during export.")
    imported_masses = [float(vertex[imported_mass_layer]) for vertex in mass_check.verts]
    if any(not math.isfinite(mass) for mass in imported_masses):
        raise RuntimeError("Re-imported Geometry LOD contains non-finite vertex mass values.")
    imported_min_mass = min(imported_masses, default=0.0)
    imported_total_mass = sum(imported_masses)
    if "6" in reference_copy_lods:
        if imported_total_mass <= 0:
            raise RuntimeError("Copied reference Geometry LOD has no positive total mass.")
        if imported_min_mass < 0:
            raise RuntimeError("Copied reference Geometry LOD contains negative vertex mass values.")
    elif imported_min_mass < 0.001:
        raise RuntimeError("Re-imported generated Geometry LOD contains unweighted vertices.")
finally:
    mass_check.free()

for copied_lod_id in reference_copy_lods:
    if copied_lod_id in {"10000", "10010", "11000", "11010"}:
        copied_lod_exists = any(
            str(obj.a3ob_properties_object.lod) == "4"
            and int(obj.a3ob_properties_object.resolution) == int(copied_lod_id) - 10000
            for obj in imported_lods
        )
    else:
        copied_lod_exists = any(str(obj.a3ob_properties_object.lod) == copied_lod_id for obj in imported_lods)
    if not copied_lod_exists:
        raise RuntimeError("Copied reference LOD did not survive P3D round-trip: " + copied_lod_id)

metadata = {
    "format": "MLOD",
    "lod_count": len(imported_lods),
    "lod_types": [str(obj.a3ob_properties_object.lod) for obj in imported_lods],
    "has_geometry_lod": True,
    "geometry_lod_round_trip": {
        "component_selection": component_group.name,
        "mass_layer": "a3ob_mass",
        "minimum_vertex_mass": imported_min_mass,
        "total_mass_kg": imported_total_mass,
        "requested_total_mass_kg": geometry_total_mass if "6" not in reference_copy_lods else imported_total_mass,
    },
    "lod_resolutions": sorted(
        [int(obj.a3ob_properties_object.resolution) for obj in imported_lods]
    ),
    "generated_visual_lods": generated_visual_lods,
    "p3d_material_assignments": material_assignments,
    "p3d_material_assignments_round_trip": material_assignments_round_trip,
    "generated_geometry_lod": generated_geometry_lod,
    "has_fire_geometry_lod": imported_fire is not None,
    "generated_fire_geometry_lod": generated_fire_geometry,
    "has_shadow_volume_lod": imported_shadow_volume is not None,
    "generated_shadow_volume_lod": generated_shadow_volume,
    "has_memory_lod": imported_memory is not None,
    "generated_memory_lod": generated_memory_lod,
    "source_model": model_path,
    "reference_template": reference_template,
    "copied_reference_lods": copied_reference_lods,
    "reference_alignment": reference_alignment,
    "source_mesh_objects": len(mesh_objects),
    "source_vertex_count": vertex_count,
    "source_polygon_count": polygon_count,
    "blender_version": bpy.app.version_string,
    "exporter": "Arma 3 Object Builder",
    "exporter_version": list(Arma3ObjectBuilder.bl_info["version"]),
    "scale_factor": scale_factor,
    "coordinate_frame": {
        "source_forward_axis": __FORWARD_AXIS__,
        "source_up_axis": __UP_AXIS__,
        "target_forward_axis": "+Y",
        "target_up_axis": "+Z",
        "basis_matrix": __BASIS_MATRIX__,
    },
    "round_trip_validated": True,
    "limitations": [
        "Geometry LOD uses one convex hull per disconnected source island; review collision fit and component mass",
        "Fire Geometry uses one convex hull per disconnected source island; connected concavities still need manual hitbox refinement",
        "Generated Shadow Volume is a conservative inset convex hull; verify shadow silhouette and LOD linkage in Object Builder and in-game",
        "Memory LOD points are user-supplied coordinates; placement and selection names need model-specific review",
        "No binarization to ODOL",
        "P3D materials require explicit p3d_materials mappings; unmapped source material slots retain their imported defaults",
    ],
}
with open(output_path + ".meta.json", "w", encoding="utf-8") as handle:
    json.dump(metadata, handle, indent=2)
'''


def _make_script(model: Path, output: Path, addon_zip: Path,
                 basis: list[list[float]], scale: float,
                 forward_axis: str, up_axis: str,
                 visual_lod_ratios: tuple[float, ...] = (0.5, 0.25),
                 geometry_total_mass: float = 1.0,
                 generate_fire_geometry: bool = False,
                 memory_points: dict | None = None,
                 reference_template: dict | None = None,
                 reference_scaling_mode: str = "uniform",
                 reference_copy_lods: tuple[str, ...] = (),
                 generate_shadow_volume: bool = False,
                 p3d_materials: dict | None = None) -> str:
    return (P3D_EXPORT_SCRIPT
            .replace("__MODEL_PATH__", json.dumps(str(model.resolve())))
            .replace("__OUTPUT_PATH__", json.dumps(str(output.resolve())))
            .replace("__ADDON_ZIP__", json.dumps(str(addon_zip.resolve())))
            .replace("__SCALE_FACTOR__", repr(float(scale)))
            .replace("__VISUAL_LOD_RATIOS__", json.dumps(list(visual_lod_ratios)))
            .replace("__VISUAL_LOD_RESOLUTIONS__", json.dumps([1.0] + [2.0 ** i for i in range(1, len(visual_lod_ratios) + 1)]))
            .replace("__GEOMETRY_TOTAL_MASS__", repr(float(geometry_total_mass)))
            .replace("__GENERATE_FIRE_GEOMETRY__", repr(bool(generate_fire_geometry)))
            .replace("__MEMORY_POINTS__", json.dumps(memory_points or {}))
            .replace("__REFERENCE_TEMPLATE__", "None" if reference_template is None else json.dumps(reference_template))
            .replace("__REFERENCE_SCALING_MODE__", json.dumps(reference_scaling_mode))
            .replace("__REFERENCE_COPY_LODS__", json.dumps(list(reference_copy_lods)))
            .replace("__GENERATE_SHADOW_VOLUME__", repr(bool(generate_shadow_volume)))
            .replace("__P3D_MATERIALS__", json.dumps(p3d_materials or {}))
            .replace("__BASIS_MATRIX__", json.dumps(basis))
            .replace("__FORWARD_AXIS__", json.dumps(forward_axis))
            .replace("__UP_AXIS__", json.dumps(up_axis)))


def export_visual_lod(blender_executable: str | Path, model_path: str | Path,
                      output_p3d: str | Path, addon_zip: str | Path,
                      scale: float = 1.0, forward_axis: str = "+Y",
                      up_axis: str = "+Z", timeout: int = 600,
                      visual_lod_ratios: tuple[float, ...] = (0.5, 0.25),
                      geometry_total_mass: float = 1.0,
                      generate_fire_geometry: bool = False,
                      memory_points: dict | None = None,
                      reference_template: dict | None = None,
                      reference_scaling_mode: str = "uniform",
                      reference_copy_lods: tuple[str, ...] = (),
                      generate_shadow_volume: bool = False,
                      p3d_materials: dict | None = None) -> dict:
    blender, model, output, addon = (
        Path(blender_executable), Path(model_path), Path(output_p3d), Path(addon_zip)
    )
    if not blender.is_file():
        raise FileNotFoundError(f"Blender executable not found: {blender}")
    if not model.is_file():
        raise FileNotFoundError(f"Input model not found: {model}")
    if model.suffix.lower() not in {".obj", ".fbx"}:
        raise ValueError("Input must be OBJ or FBX.")
    if not addon.is_file() or addon.suffix.lower() != ".zip":
        raise FileNotFoundError(
            f"Arma 3 Object Builder add-on ZIP not found or not a ZIP file: {addon}"
        )
    if not math.isfinite(float(scale)) or scale <= 0:
        raise ValueError("Scale must be a finite positive number.")
    if reference_scaling_mode not in {"uniform", "exact_xyz"}:
        raise ValueError("Reference scaling mode must be 'uniform' or 'exact_xyz'.")
    supported_reference_lods = {"2", "3", "4", "6", "9", "15", "16", "32", "10000", "10010", "11000", "11010"}
    if not isinstance(reference_copy_lods, (list, tuple)) or any(str(x) not in supported_reference_lods for x in reference_copy_lods):
        raise ValueError("Reference LOD copy selection contains an unsupported LOD type.")
    reference_copy_lods = tuple(dict.fromkeys(str(x) for x in reference_copy_lods))
    if reference_copy_lods and reference_template is None:
        raise ValueError("Reference LOD copying requires a reference MLOD template.")
    if not math.isfinite(float(geometry_total_mass)) or geometry_total_mass <= 0:
        raise ValueError("Geometry LOD total mass must be a finite positive number.")
    if geometry_total_mass < 0.001:
        raise ValueError("Geometry LOD total mass must be at least 0.001 kg.")
    if not isinstance(timeout, (int, float)) or not math.isfinite(float(timeout)) or timeout <= 0:
        raise ValueError("Timeout must be a finite positive number.")


    if not isinstance(generate_fire_geometry, bool):
        raise ValueError("Fire Geometry generation flag must be a boolean.")
    if not isinstance(generate_shadow_volume, bool):
        raise ValueError("Shadow Volume generation flag must be a boolean.")
    if p3d_materials is None:
        p3d_materials = {}
    if not isinstance(p3d_materials, dict):
        raise ValueError("P3D material mappings must be an object keyed by source Blender material name.")
    normalized_p3d_materials = {}
    for material_name, mapping in p3d_materials.items():
        if (not isinstance(material_name, str) or not material_name or not material_name.isascii()
                or len(material_name) > 63 or not isinstance(mapping, dict)):
            raise ValueError("Each P3D material mapping needs a non-empty ASCII source material name and an object.")
        texture = mapping.get("texture")
        rvmat = mapping.get("rvmat")
        if not isinstance(texture, str) or not isinstance(rvmat, str) or not texture.strip() or not rvmat.strip():
            raise ValueError(f"P3D material '{material_name}' requires both texture and rvmat paths.")
        texture = texture.strip().replace("/", chr(92))
        rvmat = rvmat.strip().replace("/", chr(92))
        for value, extension, field in ((texture, ".paa", "texture"), (rvmat, ".rvmat", "RVMAT")):
            parts = value.lstrip(chr(92)).split(chr(92))
            if (not value.startswith(chr(92)) or any(part in {"", ".", ".."} for part in parts)
                    or not value.isascii() or chr(10) in value or chr(13) in value
                    or not value.lower().endswith(extension)):
                raise ValueError(f"P3D material '{material_name}' has an invalid Arma virtual {field} path.")
        normalized_p3d_materials[material_name] = {"texture": texture, "rvmat": rvmat}
    normalized_memory_points = {}
    if memory_points is not None:
        if not isinstance(memory_points, dict):
            raise ValueError("Memory LOD points must be a JSON object of selection names to coordinates.")
        for name, values in memory_points.items():
            if not isinstance(name, str) or not name or not name.isascii():
                raise ValueError("Memory LOD selection names must be non-empty ASCII strings.")
            if len(name) > 63:
                raise ValueError(f"Memory LOD selection name is too long: {name}")
            point_list = values
            if isinstance(point_list, (tuple, list)) and len(point_list) == 3 and all(
                isinstance(value, (int, float)) and not isinstance(value, bool) for value in point_list
            ):
                point_list = [point_list]
            if not isinstance(point_list, (tuple, list)) or not point_list:
                raise ValueError(f"Memory LOD selection '{name}' must contain at least one 3D point.")
            normalized = []
            for point in point_list:
                if (not isinstance(point, (tuple, list)) or len(point) != 3
                        or any(isinstance(value, bool) or not isinstance(value, (int, float))
                               or not math.isfinite(float(value)) for value in point)):
                    raise ValueError(f"Memory LOD selection '{name}' contains an invalid 3D coordinate.")
                normalized.append([float(value) for value in point])
            normalized_memory_points[name] = normalized
    if not isinstance(visual_lod_ratios, (tuple, list)):
        raise ValueError("Visual LOD ratios must be a tuple or list of numbers.")
    ratios = [float(value) for value in visual_lod_ratios]
    if any(not math.isfinite(value) or value <= 0 or value >= 1 for value in ratios):
        raise ValueError("Each visual LOD ratio must be finite and strictly between 0 and 1.")
    if any(ratios[index] <= ratios[index + 1] for index in range(len(ratios) - 1)):
        raise ValueError("Visual LOD ratios must be in strictly descending order.")
    basis = build_coordinate_frame(forward_axis, up_axis).tolist()
    output.parent.mkdir(parents=True, exist_ok=True)
    metadata_path = Path(str(output) + ".meta.json")
    error_path = Path(str(output) + ".error.txt")
    output.unlink(missing_ok=True)
    metadata_path.unlink(missing_ok=True)
    error_path.unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="gpt_pipeline_p3d_") as temp:
        script = Path(temp) / "export_visual_lod.py"
        script.write_text(
            _make_script(model, output, addon, basis, scale, forward_axis, up_axis,
                         tuple(ratios), geometry_total_mass,
                         generate_fire_geometry, normalized_memory_points, reference_template,
                         reference_scaling_mode, reference_copy_lods, generate_shadow_volume,
                         normalized_p3d_materials),
            encoding="utf-8",
        )
        command = [
            str(blender), "--background", "--factory-startup", "-noaudio",
            "--python-exit-code", "1", "--python", str(script)
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired as exc:
            partial = exc.stderr or exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            raise TimeoutError(
                f"Blender P3D export exceeded the {timeout}-second timeout. "
                f"{str(partial)[-4000:]}"
            ) from exc
        except OSError as exc:
            raise RuntimeError(f"Could not start Blender for P3D export: {exc}") from exc

    diagnostics = ((result.stderr or "") + "\n" + (result.stdout or ""))[-10000:]
    if result.returncode:
        error_path = Path(str(output) + ".error.txt")
        traceback_text = error_path.read_text(encoding="utf-8", errors="replace") if error_path.is_file() else ""
        detail = traceback_text or diagnostics
        raise RuntimeError(
            f"Blender P3D export failed (exit {result.returncode}):\n{detail[-12000:]}"
        )
    if not output.is_file() or output.stat().st_size < 8:
        raise RuntimeError(
            "Blender returned success but did not create a P3D file.\n" + diagnostics
        )
    if output.read_bytes()[:4] != b"MLOD":
        raise RuntimeError("P3D output does not have the expected MLOD signature.")
    if not metadata_path.is_file():
        raise RuntimeError("P3D was written but its validation metadata is missing.")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"P3D metadata is invalid: {exc}") from exc
    if metadata.get("format") != "MLOD" or not metadata.get("round_trip_validated"):
        raise RuntimeError("P3D exporter did not confirm a successful MLOD round-trip.")
    geometry_validation = metadata.get("geometry_lod_round_trip", {})
    if not metadata.get("has_geometry_lod"):
        raise RuntimeError("P3D export did not retain the Geometry LOD.")
    if (str(geometry_validation.get("component_selection", "")).lower() != "component01"
            or geometry_validation.get("mass_layer") != "a3ob_mass"
            or ("6" in reference_copy_lods and geometry_validation.get("total_mass_kg", 0) <= 0)
            or ("6" not in reference_copy_lods and geometry_validation.get("minimum_vertex_mass", 0) < 0.001)
            or ("6" not in reference_copy_lods and abs(geometry_validation.get("total_mass_kg", 0) - geometry_total_mass) > max(0.001, geometry_total_mass * 0.02))):
        raise RuntimeError("P3D Geometry LOD failed component or vertex-mass round-trip validation.")
    if metadata.get("has_fire_geometry_lod") is not bool(generate_fire_geometry or "15" in reference_copy_lods):
        raise RuntimeError("Fire Geometry LOD presence does not match the requested setting.")
    if metadata.get("has_memory_lod") is not bool(bool(normalized_memory_points) or "9" in reference_copy_lods):
        raise RuntimeError("Memory LOD presence does not match the supplied memory points.")
    return {
        "status": "exported",
        "format": "MLOD",
        "p3d_path": str(output),
        "metadata_path": str(metadata_path),
        "lod_count": metadata.get("lod_count", 0),
        "metadata": metadata,
        "stdout": (result.stdout or "")[-3000:],
    }
