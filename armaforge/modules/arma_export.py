from __future__ import annotations

from pathlib import Path

from armaforge.modules.arma_config import export_arma_config


def safe_class_name(value: str) -> str:
    import re
    name = re.sub(r"[^A-Za-z0-9_]", "_", str(value))
    if not name or name[0].isdigit():
        name = "AF_" + name
    return name


def export_arma_starters(output_dir: str | Path, model_name: str,
                         memory_points: dict | None = None,
                         config_options: dict | None = None) -> dict:
    """Backward-compatible name for the expanded config generator."""
    return export_arma_config(output_dir, model_name, memory_points, config_options)
