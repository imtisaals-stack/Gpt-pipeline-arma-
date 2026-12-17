from __future__ import annotations

import json
import math
import re
from pathlib import Path

_IDENT = re.compile(r"^[A-Za-z0-9_]+$")


def _id(value, field):
    value = str(value or "")
    if not _IDENT.fullmatch(value):
        raise ValueError(f"{field} must be a valid Arma config identifier.")
    return value


def _q(value):
    return json.dumps(str(value), ensure_ascii=True)


def _num(value, field, minimum=None):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be numeric.") from None
    if not math.isfinite(value) or (minimum is not None and value < minimum):
        raise ValueError(f"{field} must be finite" + (f" and >= {minimum}." if minimum is not None else "."))
    return value


def _strings(value, field):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"{field} must be an array of non-empty strings.")
    return value


def export_arma_config(output_dir: str | Path, model_name: str,
                       memory_points: dict | None = None,
                       options: dict | None = None) -> dict:
    """Generate editable config.cpp, model.cfg, RVMAT and memory-point JSON starters."""
    opts = options or {}
    if not isinstance(opts, dict):
        raise ValueError("Arma configuration settings must be a JSON object.")
    defaults = {
        "generic": ("CfgVehicles", "ThingX", ["A3_Data_F"]),
        "static_object": ("CfgVehicles", "ThingX", ["A3_Structures_F"]),
        "vehicle_component": ("CfgVehicles", "AllVehicles", ["A3_Soft_F"]),
        "weapon": ("CfgWeapons", "Rifle_Base_F", ["A3_Weapons_F"]),
        "magazine": ("CfgMagazines", "CA_Magazine", ["A3_Weapons_F"]),
    }
    kind = opts.get("asset_type", "generic")
    if kind not in defaults:
        raise ValueError("asset_type must be generic, static_object, vehicle_component, weapon, or magazine.")
    cfg_root, default_parent, default_addons = defaults[kind]
    default_class = re.sub(r"[^A-Za-z0-9_]", "_", model_name)
    if not default_class or default_class[0].isdigit():
        default_class = "AF_" + default_class
    class_name = _id(opts.get("class_name", default_class), "class_name")
    parent = _id(opts.get("parent_class", default_parent), "parent_class")
    display = str(opts.get("display_name", model_name)).strip()
    addon_prefix = str(opts.get("addon_prefix", "armaforge/addon")).replace(chr(92), "/").strip("/")
    if (not addon_prefix or any(part in {"", ".", ".."} for part in addon_prefix.split("/"))
            or ":" in addon_prefix or any(ch in addon_prefix for ch in ('"', chr(10), chr(13)))):
        raise ValueError("addon_prefix must be a safe relative virtual path.")
    virtual_prefix = addon_prefix.replace("/", chr(92))
    model = str(opts.get("model_path", chr(92) + virtual_prefix + chr(92) + "ArmaForge" + chr(92) + class_name + ".p3d")).strip()
    normalized_model = model.replace(chr(92), "/").strip("/")
    normalized_prefix_parts = addon_prefix.split("/")
    model_parts = normalized_model.split("/")
    if (not display or not model or any(part in {"", ".", ".."} for part in model_parts)
            or ":" in model_parts[0] or len(model_parts) <= len(normalized_prefix_parts)
            or tuple(part.lower() for part in model_parts[:len(normalized_prefix_parts)]) != tuple(part.lower() for part in normalized_prefix_parts)
            or any(ch in model for ch in ('"', chr(10), chr(13)))):
        raise ValueError("display_name must be non-empty and model_path must be a safe virtual path beneath addon_prefix.")
    model_file_stem = model.replace(chr(92), "/").rsplit("/", 1)[-1].rsplit(".", 1)[0]
    model_cfg_class = _id(model_file_stem, "model filename for CfgModels")
    author = str(opts.get("author", "")).strip()
    required = _strings(opts.get("required_addons", default_addons), "required_addons")
    scope = int(_num(opts.get("scope", 2), "scope", 0))
    if scope not in (0, 1, 2):
        raise ValueError("scope must be 0, 1, or 2.")
    magazines = [_id(x, "magazine class") for x in _strings(opts.get("magazines", []), "magazines")]
    ammo = str(opts.get("ammo", "")).strip()
    if ammo:
        ammo = _id(ammo, "ammo")
    count = int(_num(opts.get("count", 30), "count", 1))
    speed = _num(opts.get("init_speed", 900), "init_speed", 0)
    picture = str(opts.get("picture", "")).strip()
    selections = _strings(opts.get("hidden_selections", []), "hidden_selections")
    textures = _strings(opts.get("hidden_textures", []), "hidden_textures")
    materials = _strings(opts.get("hidden_selections_materials", []), "hidden_selections_materials")
    if textures and len(textures) != len(selections):
        raise ValueError("hidden_textures and hidden_selections must have equal lengths.")
    if materials and len(materials) != len(selections):
        raise ValueError("hidden_selections_materials and hidden_selections must have equal lengths.")
    p3d_materials = opts.get("p3d_materials", {})
    if not isinstance(p3d_materials, dict):
        raise ValueError("p3d_materials must map source Blender material names to texture/RVMAT objects.")
    for material_name, mapping in p3d_materials.items():
        if (not isinstance(material_name, str) or not material_name.strip()
                or not isinstance(mapping, dict)
                or not isinstance(mapping.get("texture"), str) or not mapping["texture"].strip()
                or not isinstance(mapping.get("rvmat"), str) or not mapping["rvmat"].strip()):
            raise ValueError("Each p3d_materials entry requires a source material name, texture path and RVMAT path.")
    custom_rvmats = opts.get("rvmat_files", {})
    if not isinstance(custom_rvmats, dict) or any(
        not isinstance(destination, str) or not destination.strip()
        or not isinstance(source, str) or not source.strip()
        for destination, source in custom_rvmats.items()
    ):
        raise ValueError("rvmat_files must map non-empty addon-relative destinations to local source paths.")

    skeleton = _id(opts.get("skeleton_name", class_name + "_Skeleton"), "skeleton_name")
    bones = opts.get("skeleton_bones", [])
    if not isinstance(bones, list):
        raise ValueError("skeleton_bones must be an array of [bone, parent] pairs.")
    bone_values = []
    for pair in bones:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Each skeleton_bones entry must be [bone, parent].")
        bone_values.extend([_q(_id(pair[0], "bone")), _q(str(pair[1]))])
    sections = _strings(opts.get("sections", []), "sections")
    animations = opts.get("animations", [])
    if not isinstance(animations, list) or any(not isinstance(a, dict) for a in animations):
        raise ValueError("animations must be an array of objects.")
    anim_blocks = []
    for a in animations:
        name = _id(a.get("name"), "animation name")
        typ = a.get("type", "rotation")
        if typ not in {"rotation", "translation", "hide"}:
            raise ValueError(f"{name}: animation type must be rotation, translation, or hide.")
        selection = str(a.get("selection", "")).strip()
        if not selection:
            raise ValueError(f"{name}: selection is required.")
        source = _id(a.get("source", "user"), "animation source")
        minimum = _num(a.get("min_value", 0), f"{name}.min_value")
        maximum = _num(a.get("max_value", 1), f"{name}.max_value")
        start = _num(a.get("start_value", 0), f"{name}.start_value")
        end = _num(a.get("end_value", 1), f"{name}.end_value")
        lines = [f"            type = {_q(typ)};", f"            source = {_q(source)};",
                 f"            selection = {_q(selection)};", f"            memory = {1 if a.get('memory', True) else 0};",
                 f"            minValue = {minimum:g};", f"            maxValue = {maximum:g};"]
        axis = str(a.get("axis", "")).strip()
        if axis:
            lines.append(f"            axis = {_q(axis)};")
        if typ == "rotation":
            lines += [f"            angle0 = {start:g};", f"            angle1 = {end:g};"]
        elif typ == "translation":
            lines += [f"            offset0 = {start:g};", f"            offset1 = {end:g};"]
        else:
            lines.append(f"            hideValue = {end:g};")
        anim_blocks.append(f"        class {name}\n        {{\n" + "\n".join(lines) + "\n        };")

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    units = [class_name] if cfg_root == "CfgVehicles" else []
    weapons = [class_name] if cfg_root in {"CfgWeapons", "CfgMagazines"} else []
    patch = (
        "class CfgPatches\n{\n"
        f"    class {class_name}_Patch\n    {{\n"
        "        units[] = {" + ", ".join(_q(x) for x in units) + "};\n"
        "        weapons[] = {" + ", ".join(_q(x) for x in weapons) + "};\n"
        "        requiredVersion = 2.00;\n"
        "        requiredAddons[] = {" + ", ".join(_q(x) for x in required) + "};\n"
        "    };\n};\n"
    )
    props = [f"        scope = {scope};", f"        displayName = {_q(display)};",
             f"        model = {_q(model)};"]
    if author:
        props.append(f"        author = {_q(author)};")
    if kind == "weapon" and magazines:
        props.append("        magazines[] = {" + ", ".join(_q(x) for x in magazines) + "};")
    if kind == "magazine":
        if ammo:
            props.append(f"        ammo = {_q(ammo)};")
        props += [f"        count = {count};", f"        initSpeed = {speed:g};"]
        if picture:
            props.append(f"        picture = {_q(picture)};")
    if selections:
        props.append("        hiddenSelections[] = {" + ", ".join(_q(x) for x in selections) + "};")
    if textures:
        props.append("        hiddenSelectionsTextures[] = {" + ", ".join(_q(x) for x in textures) + "};")
    if materials:
        props.append("        hiddenSelectionsMaterials[] = {" + ", ".join(_q(x) for x in materials) + "};")
    animation_sources = opts.get("animation_sources", [])
    if not isinstance(animation_sources, list) or any(not isinstance(item, dict) for item in animation_sources):
        raise ValueError("animation_sources must be an array of objects.")
    source_blocks = []
    for item in animation_sources:
        source_name = _id(item.get("name"), "animation source name")
        source_type = _id(item.get("source", "user"), "animation source type")
        period = _num(item.get("anim_period", 1), f"{source_name}.anim_period", 0.000001)
        phase = _num(item.get("init_phase", 0), f"{source_name}.init_phase")
        source_blocks.append(f"        class {source_name} {{ source = {_q(source_type)}; animPeriod = {period:g}; initPhase = {phase:g}; }};")
    if source_blocks:
        props.append("        class AnimationSources" + chr(10) + "        {" + chr(10) + chr(10).join(source_blocks) + chr(10) + "        };")
    config_path = output / "config.cpp"
    config_path.write_text(
        "// Generated starter. Confirm parent class and requiredAddons for the target game/mod.\n"
        + patch + f"\nclass {cfg_root}\n{{\n    class {parent};\n"
        + f"    class {class_name}: {parent}\n    {{\n" + "\n".join(props) + "\n    };\n};\n",
        encoding="utf-8")

    sections_text = ", ".join(_q(x) for x in sections)
    bones_text = ", ".join(bone_values)
    animations_text = ""
    if anim_blocks:
        animations_text = "\n        class Animations\n        {\n" + "\n".join(anim_blocks) + "\n        };"
    model_cfg_path = output / "model.cfg"
    model_cfg_path.write_text(
        "// Generated model.cfg. All bones, sections and animation selections must exist in the P3D.\n"
        + f"class CfgSkeletons\n{{\n    class {skeleton}\n    {{\n"
        + f"        isDiscrete = 1;\n        skeletonInherit = \"\";\n        skeletonBones[] = {{{bones_text}}};\n    }};\n}};\n\n"
        + f"class CfgModels\n{{\n    class Default\n    {{\n        sectionsInherit = \"\";\n"
        + f"        sections[] = {{{sections_text}}};\n        skeletonName = {_q(skeleton if bones else '')};\n    }};\n"
        + f"    class {model_cfg_class}: Default\n    {{{animations_text}\n    }};\n}};\n",
        encoding="utf-8")

    rvmat_textures = opts.get("rvmat_textures", {})
    if not isinstance(rvmat_textures, dict) or any(k not in {"stage1", "stage2", "stage3", "stage4", "stage5"} or not isinstance(v, str) for k, v in rvmat_textures.items()):
        raise ValueError("rvmat_textures must map stage1 through stage5 to texture paths.")
    stages = []
    for key, value in sorted(rvmat_textures.items()):
        stages.append(f' class Stage{key[5:]} {{ texture = {_q(value)}; uvSource = "tex"; }};')
    rvmat_path = output / f"{class_name}.rvmat"
    rvmat_path.write_text(
        "// Starter RVMAT; verify shader stages and texture paths.\n"
        'ambient[] = {1,1,1,1};\ndiffuse[] = {1,1,1,1};\nforcedDiffuse[] = {0,0,0,0};\n'
        'emmisive[] = {0,0,0,1};\nspecular[] = {0.2,0.2,0.2,1};\nspecularPower = 20;\n'
        'PixelShaderID = "Super";\nVertexShaderID = "Super";\n' + "\n".join(stages) + "\n",
        encoding="utf-8")
    memory_path = output / "memory_points.json"
    memory_path.write_text(json.dumps(memory_points or {}, indent=2), encoding="utf-8")
    return {
        "config_cpp": str(config_path), "model_cfg": str(model_cfg_path),
        "rvmat": str(rvmat_path), "memory_points_json": str(memory_path),
        "asset_type": kind, "class_name": class_name,
        "limitations": [
            "Verify inheritance parent classes and requiredAddons against the target game/mod.",
            "Skeleton bones, sections and animation selections must match P3D named selections.",
            "Weapon, magazine and vehicle gameplay parameters require asset-specific authoring and in-game tests.",
            "RVMAT shader/texture stages require model-specific validation.",
            "No P3D generation",
            "The config generator does not generate P3D files; the pipeline exports P3D in a separate stage.",
            "The pipeline has a separate optional Addon Builder packaging stage."
        ]
    }
