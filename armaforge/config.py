from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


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

    @classmethod
    def load(cls) -> "Settings":
        path = settings_path()
        if not path.exists():
            return cls()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            defaults = asdict(cls())
            return cls(**{key: data.get(key, value) for key, value in defaults.items()})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> Path:
        path = settings_path()
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
        return path
