from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

AXIS_OPTIONS = ("+X", "-X", "+Y", "-Y", "+Z", "-Z")


def settings_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    folder = root / "GptPipelineArma"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "settings.json"


@dataclass
class Settings:
    blender_executable: str = ""
    output_directory: str = str(Path.home() / "GptPipelineArmaProjects")
    segmentation_checkpoint: str = ""
    forward_axis: str = "+Y"
    up_axis: str = "+Z"
    scale_factor: str = "1.0"
    p3d_addon_zip: str = ""
    legacy_armatoolbox_zip: str = ""
    o2script_executable: str = ""
    geometry_mass_kg: str = "1.0"
    fire_geometry_enabled: str = "false"
    shadow_volume_enabled: str = "false"
    memory_points_json: str = "{}"
    reference_mlod_path: str = ""
    reference_scaling_mode: str = "uniform"
    reference_copy_geometry: str = "false"
    reference_copy_fire_geometry: str = "false"
    reference_copy_memory: str = "false"
    reference_copy_land_contact: str = "false"
    reference_copy_roadway: str = "false"
    reference_copy_paths: str = "false"
    reference_copy_hitpoints: str = "false"
    reference_copy_view_geometry: str = "false"
    reference_copy_shadow_volume: str = "false"
    arma_config_json: str = '{"asset_type":"generic"}'
    paa_converter_executable: str = ""
    texture_input_directory: str = ""
    texture_conversion_enabled: str = "false"
    texture_conversion_recursive: str = "false"
    pbo_build_enabled: str = "false"
    addon_builder_executable: str = ""
    addon_prefix: str = "armaforge/addon"
    addon_project_root: str = ""
    binarize_executable: str = ""
    addon_signing_key: str = ""
    addon_pack_only: str = "false"

    @classmethod
    def load(cls) -> "Settings":
        try:
            path = settings_path()
            if not path.exists():
                return cls()
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return cls()
            defaults = asdict(cls())
            values = {key: data.get(key, value) for key, value in defaults.items()}
            if not all(isinstance(value, str) for value in values.values()):
                return cls()
            if values["fire_geometry_enabled"] not in {"true", "false"} or values["shadow_volume_enabled"] not in {"true", "false"}:
                return cls()
            if values["texture_conversion_enabled"] not in {"true", "false"} or values["texture_conversion_recursive"] not in {"true", "false"}:
                return cls()
            if values["pbo_build_enabled"] not in {"true", "false"} or values["addon_pack_only"] not in {"true", "false"}:
                return cls()
            if values["reference_scaling_mode"] not in {"uniform", "exact_xyz"}:
                return cls()
            reference_copy_keys = ("reference_copy_geometry", "reference_copy_fire_geometry", "reference_copy_memory", "reference_copy_land_contact", "reference_copy_roadway", "reference_copy_paths", "reference_copy_hitpoints", "reference_copy_view_geometry", "reference_copy_shadow_volume")
            if any(values[key] not in {"true", "false"} for key in reference_copy_keys):
                return cls()
            try:
                memory_points = json.loads(values["memory_points_json"])
            except ValueError:
                return cls()
            if not isinstance(memory_points, dict):
                return cls()
            try:
                arma_config = json.loads(values["arma_config_json"])
            except ValueError:
                return cls()
            if not isinstance(arma_config, dict):
                return cls()
            if values["forward_axis"] not in AXIS_OPTIONS or values["up_axis"] not in AXIS_OPTIONS:
                return cls()
            if values["forward_axis"][-1] == values["up_axis"][-1]:
                return cls()
            try:
                scale = float(values["scale_factor"])
            except ValueError:
                return cls()
            if not math.isfinite(scale) or scale <= 0:
                return cls()
            try:
                geometry_mass = float(values["geometry_mass_kg"])
            except ValueError:
                return cls()
            if not math.isfinite(geometry_mass) or geometry_mass < 0.001:
                return cls()
            return cls(**values)
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> Path:
        path = settings_path()
        payload = json.dumps(asdict(self), indent=2)
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent,
                prefix=path.name + ".", suffix=".tmp", delete=False
            ) as handle:
                temporary_path = Path(handle.name)
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, path)
        except OSError:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
            raise
        return path
