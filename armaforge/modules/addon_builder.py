from __future__ import annotations

import shutil
import subprocess
from pathlib import Path, PurePosixPath


_INCLUDE_PATTERNS = "*.p3d;*.paa;*.rvmat;*.rtm;*.sqf;*.xml;*.bisurf;*.hpp;*.h;*.fxy;*.cfg"


def prepare_addon_source(output_directory: str | Path, model_p3d: str | Path,
                         config_options: dict | None = None,
                         texture_input_directory: str | Path | None = None,
                         addon_prefix: str = "armaforge/addon",
                         recursive_textures: bool = False) -> Path:
    output = Path(output_directory)
    addon_name = str(addon_prefix).replace(chr(92), "/").strip("/").split("/")[-1] or "addon"
    source = output / addon_name
    if source.exists():
        shutil.rmtree(source)
    source.mkdir(parents=True)
    for name in ("config.cpp", "model.cfg", "memory_points.json"):
        path = output / name
        if path.is_file():
            shutil.copy2(path, source / name)
    default_model_path = chr(92) + addon_prefix.replace("/", chr(92)) + chr(92) + "ArmaForge" + chr(92) + Path(model_p3d).name
    model_path = str((config_options or {}).get("model_path", default_model_path))
    relative = PurePosixPath(model_path.replace(chr(92), "/").lstrip("/"))
    prefix_parts = PurePosixPath(addon_prefix.replace(chr(92), "/").strip("/")).parts
    if (".." in relative.parts or not relative.parts or ":" in relative.parts[0]
            or tuple(part.lower() for part in relative.parts[:len(prefix_parts)]) != tuple(part.lower() for part in prefix_parts)):
        raise ValueError("model_path must begin with the configured PBO prefix and remain inside the addon source directory.")
    relative = PurePosixPath(*relative.parts[len(prefix_parts):])
    if not relative.parts:
        raise ValueError("model_path must identify a P3D file below the PBO prefix.")
    target = source.joinpath(*relative.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    model_file = Path(model_p3d)
    if not model_file.is_file():
        raise FileNotFoundError(f"Exported P3D model not found: {model_file}")
    shutil.copy2(model_file, target)

    rvmat_files = list(output.glob("*.rvmat"))
    if rvmat_files:
        material_dir = source / "ArmaForge"
        material_dir.mkdir(parents=True, exist_ok=True)
        for material in rvmat_files:
            shutil.copy2(material, material_dir / material.name)

    textures = source / "ArmaForge" / "textures"
    if texture_input_directory:
        texture_root = Path(texture_input_directory)
        if texture_root.is_dir():
            texture_files = texture_root.rglob("*.paa") if recursive_textures else texture_root.glob("*.paa")
            for item in texture_files:
                relative_texture = item.relative_to(texture_root)
                destination = textures / relative_texture
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, destination)
    converted = output / "textures"
    if converted.is_dir():
        for item in converted.rglob("*.paa"):
            relative_texture = item.relative_to(converted)
            destination = textures / relative_texture
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, destination)

    (source / "$PBOPREFIX$").write_text(addon_prefix.replace("/", chr(92)) + chr(10), encoding="utf-8")
    (output / "AddonBuilder_Includes.txt").write_text(_INCLUDE_PATTERNS, encoding="utf-8")
    return source


def build_pbo(addon_builder_executable: str | Path, source_directory: str | Path,
              output_directory: str | Path, addon_prefix: str,
              project_root: str | Path | None = None,
              temp_directory: str | Path | None = None,
              binarize_executable: str | Path | None = None,
              signing_key: str | Path | None = None,
              pack_only: bool = False, timeout: int = 1800) -> dict:
    builder = Path(addon_builder_executable)
    source = Path(source_directory)
    output = Path(output_directory)
    if not builder.is_file():
        raise FileNotFoundError(f"AddonBuilder.exe not found: {builder}")
    if not source.is_dir() or not (source / "config.cpp").is_file():
        raise ValueError("Addon source directory must exist and contain config.cpp.")
    normalized_prefix = addon_prefix.replace(chr(92), "/").strip("/")
    if (not normalized_prefix or any(part in {"", ".", ".."} for part in normalized_prefix.split("/"))
            or ":" in normalized_prefix or any(ch in addon_prefix for ch in ('"', chr(10), chr(13)))):
        raise ValueError("Addon prefix must be a non-empty relative virtual path without traversal or drive names.")
    if not isinstance(pack_only, bool):
        raise ValueError("pack_only must be a boolean.")
    output.mkdir(parents=True, exist_ok=True)
    # Never accept a stale PBO from a previous run as this build's output.
    expected_pbo = output / (source.name + ".pbo")
    expected_pbo.unlink(missing_ok=True)
    include_file = source.parent / "AddonBuilder_Includes.txt"
    if not include_file.is_file():
        include_file.write_text(_INCLUDE_PATTERNS, encoding="utf-8")
    command = [str(builder), str(source), str(output), "-clear",
               f"-prefix={addon_prefix.replace('/', chr(92))}", f"-project={Path(project_root or source).resolve()}",
               f"-include={include_file.resolve()}"]
    if temp_directory:
        Path(temp_directory).mkdir(parents=True, exist_ok=True)
        command.append(f"-temp={Path(temp_directory).resolve()}")
    if binarize_executable:
        if not Path(binarize_executable).is_file():
            raise FileNotFoundError(f"Binarize executable not found: {binarize_executable}")
        command.append(f"-binarize={Path(binarize_executable).resolve()}")
    if signing_key:
        if not Path(signing_key).is_file():
            raise FileNotFoundError(f"Signing key not found: {signing_key}")
        command.append(f"-sign={Path(signing_key).resolve()}")
    if pack_only:
        command.append("-packonly")
    try:
        result = subprocess.run(command, capture_output=True, text=True,
                                timeout=timeout, check=False)
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"Addon Builder exceeded {timeout} seconds.") from exc
    if result.returncode != 0:
        raise RuntimeError("Addon Builder failed (exit %s): %s" %
                           (result.returncode, ((result.stderr or "") + "\n" + (result.stdout or ""))[-8000:]))
    pbo = expected_pbo
    if not pbo.is_file():
        raise RuntimeError("Addon Builder returned success but did not create the expected fresh PBO: " + str(pbo))
    return {"status": "built", "pbo_path": str(pbo), "size_bytes": pbo.stat().st_size,
            "command": command, "pack_only": pack_only,
            "binarization_status": "skipped" if pack_only else "requested_not_independently_verified",
            "signed": bool(signing_key),
            "stdout": (result.stdout or "")[-8000:],
            "stderr": (result.stderr or "")[-8000:]}
