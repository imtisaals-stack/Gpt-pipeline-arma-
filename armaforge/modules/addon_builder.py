from __future__ import annotations

import shutil
import subprocess
from pathlib import Path, PurePosixPath


_INCLUDE_PATTERNS = "*.p3d;*.paa;*.rvmat;*.rtm;*.sqf;*.xml;*.bisurf;*.hpp;*.h;*.fxy;*.cfg"


def _normalize_prefix(addon_prefix: str) -> tuple[str, tuple[str, ...]]:
    normalized = str(addon_prefix).replace(chr(92), "/").strip("/")
    parts = tuple(normalized.split("/"))
    if (not normalized or any(part in {"", ".", ".."} for part in parts)
            or ":" in parts[0] or any(ch in normalized for ch in ('"', chr(10), chr(13)))):
        raise ValueError("Addon prefix must be a safe relative virtual path without traversal or drive names.")
    return normalized, parts


def _addon_relative_path(value: str, addon_prefix: str, field: str) -> PurePosixPath | None:
    raw = str(value).strip().replace(chr(92), "/")
    if not raw:
        raise ValueError(f"{field} path cannot be empty.")
    absolute = raw.startswith("/")
    parts = raw.lstrip("/").split("/")
    if (not parts or any(part in {"", ".", ".."} for part in parts)
            or ":" in parts[0] or any(ch in raw for ch in ('"', chr(10), chr(13)))):
        raise ValueError(f"{field} path is unsafe: {value}")
    _, prefix_parts = _normalize_prefix(addon_prefix)
    if tuple(part.lower() for part in parts[:len(prefix_parts)]) == tuple(part.lower() for part in prefix_parts):
        parts = parts[len(prefix_parts):]
    elif absolute:
        # Absolute paths outside this addon's PBO prefix are external game/mod assets.
        return None
    if not parts:
        raise ValueError(f"{field} path must identify a file below the addon prefix.")
    return PurePosixPath(*parts)


def _verify_staged_reference(source: Path, value: str, addon_prefix: str,
                             extension: str, field: str) -> None:
    relative = _addon_relative_path(value, addon_prefix, field)
    if relative is None:
        return
    if relative.suffix.lower() != extension:
        raise ValueError(f"{field} must use the {extension} extension: {value}")
    target = source.joinpath(*relative.parts)
    if not target.is_file():
        raise FileNotFoundError(f"{field} references an addon-local file that was not staged: {value}")


def prepare_addon_source(output_directory: str | Path, model_p3d: str | Path,
                         config_options: dict | None = None,
                         texture_input_directory: str | Path | None = None,
                         addon_prefix: str = "armaforge/addon",
                         recursive_textures: bool = False) -> Path:
    output = Path(output_directory)
    normalized_prefix, prefix_parts = _normalize_prefix(addon_prefix)
    output.mkdir(parents=True, exist_ok=True)
    source = output / prefix_parts[-1]
    output_resolved = output.resolve()
    source_resolved = source.resolve()
    if source_resolved == output_resolved or not source_resolved.is_relative_to(output_resolved):
        raise ValueError("Addon source directory must remain inside the configured output directory.")
    if source.is_symlink():
        raise ValueError("Addon source directory cannot be a symbolic link.")
    if source.exists():
        shutil.rmtree(source)
    source.mkdir(parents=True)
    for name in ("config.cpp", "model.cfg", "memory_points.json"):
        path = output / name
        if path.is_file():
            shutil.copy2(path, source / name)
    default_model_path = chr(92) + normalized_prefix.replace("/", chr(92)) + chr(92) + "ArmaForge" + chr(92) + Path(model_p3d).name
    model_path = str((config_options or {}).get("model_path", default_model_path))
    model_virtual = model_path.strip().replace(chr(92), "/").lstrip("/")
    if not model_virtual.lower().startswith(normalized_prefix.lower() + "/"):
        raise ValueError("model_path must begin with the configured PBO prefix.")
    relative = _addon_relative_path(model_path, normalized_prefix, "model_path")
    if relative is None or relative.suffix.lower() != ".p3d":
        raise ValueError("model_path must begin with the configured PBO prefix and identify a P3D inside the addon.")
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

    custom_rvmat_files = (config_options or {}).get("rvmat_files", {})
    if not isinstance(custom_rvmat_files, dict):
        raise ValueError("rvmat_files must map addon-relative RVMAT paths to local source files.")
    for destination_path, source_path in custom_rvmat_files.items():
        relative_rvmat = _addon_relative_path(destination_path, normalized_prefix, "rvmat_files destination")
        if relative_rvmat is None or relative_rvmat.suffix.lower() != ".rvmat":
            raise ValueError("Each rvmat_files destination must be an addon-local .rvmat path.")
        if not isinstance(source_path, (str, Path)) or not str(source_path).strip():
            raise ValueError(f"Custom RVMAT source for {destination_path} must be a local file path.")
        local_rvmat = Path(source_path).expanduser()
        if not local_rvmat.is_file():
            raise FileNotFoundError(f"Custom RVMAT source file not found: {local_rvmat}")
        target_rvmat = source.joinpath(*relative_rvmat.parts)
        if target_rvmat.exists():
            raise ValueError(f"Custom RVMAT destination conflicts with an already staged file: {destination_path}")
        target_rvmat.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(local_rvmat, target_rvmat)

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

    (source / "$PBOPREFIX$").write_text(normalized_prefix.replace("/", chr(92)) + chr(10), encoding="utf-8")
    (output / "AddonBuilder_Includes.txt").write_text(_INCLUDE_PATTERNS, encoding="utf-8")

    options = config_options or {}
    for value in options.get("hidden_selections_materials", []):
        _verify_staged_reference(source, value, normalized_prefix, ".rvmat", "hiddenSelectionsMaterials")
    for value in options.get("hidden_textures", []):
        _verify_staged_reference(source, value, normalized_prefix, ".paa", "hiddenSelectionsTextures")
    for value in (options.get("rvmat_textures", {}) or {}).values():
        _verify_staged_reference(source, value, normalized_prefix, ".paa", "RVMAT texture stage")
    for material_name, mapping in (options.get("p3d_materials", {}) or {}).items():
        if not isinstance(mapping, dict):
            raise ValueError(f"P3D material mapping '{material_name}' must be an object.")
        _verify_staged_reference(source, mapping.get("texture", ""), normalized_prefix, ".paa", "P3D material texture")
        _verify_staged_reference(source, mapping.get("rvmat", ""), normalized_prefix, ".rvmat", "P3D material RVMAT")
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
    normalized_prefix, _ = _normalize_prefix(addon_prefix)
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
               f"-prefix={normalized_prefix.replace('/', chr(92))}", f"-project={Path(project_root or source).resolve()}",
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
