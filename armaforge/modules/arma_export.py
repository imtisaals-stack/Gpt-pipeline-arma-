from __future__ import annotations

import json
import re
from pathlib import Path


def safe_class_name(value: str) -> str:
    name = re.sub(r"[^A-Za-z0-9_]", "_", value)
    if not name or name[0].isdigit():
        name = "AF_" + name
    return name


def export_arma_starters(output_dir: str | Path, model_name: str,
                         memory_points: dict | None = None) -> dict:
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    class_name = safe_class_name(model_name)
    config = output / "config.cpp"
    rvmat = output / f"{class_name}.rvmat"
    memory = output / "memory_points.json"

    config.write_text(f"""// Starter template only; adapt for the actual Arma asset.
class CfgPatches
{{
    class {class_name}_Patch
    {{
        units[] = {{}};
        weapons[] = {{}};
        requiredVersion = 2.00;
        requiredAddons[] = {{}};
    }};
}};
""", encoding="utf-8")
    rvmat.write_text("""// Starter RVMAT template. Texture and shader paths need authoring.
ambient[] = {1,1,1,1};
diffuse[] = {1,1,1,1};
forcedDiffuse[] = {0,0,0,0};
emmisive[] = {0,0,0,1};
specular[] = {0.2,0.2,0.2,1};
specularPower = 20;
PixelShaderID = "Super";
VertexShaderID = "Super";
""", encoding="utf-8")
    memory.write_text(json.dumps(memory_points or {}, indent=2), encoding="utf-8")
    return {"config_cpp": str(config), "rvmat": str(rvmat),
            "memory_points_json": str(memory),
            "limitations": ["No P3D generation", "No memory LOD creation",
                           "No PAA conversion", "No PBO packaging"]}
