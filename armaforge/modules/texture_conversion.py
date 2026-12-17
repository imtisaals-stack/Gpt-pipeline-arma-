from __future__ import annotations

import subprocess
from pathlib import Path


def convert_texture_directory(executable: str | Path, input_directory: str | Path,
                              output_directory: str | Path, recursive: bool = False,
                              timeout: int = 180, log=None) -> dict:
    """Convert PAA files to PNG and PNG files to PAA using the companion CLI."""
    tool = Path(executable)
    source = Path(input_directory)
    output = Path(output_directory)
    if not tool.is_file():
        raise FileNotFoundError(f"PAA converter executable not found: {tool}")
    if not source.is_dir():
        raise NotADirectoryError(f"Texture input directory not found: {source}")
    if timeout <= 0:
        raise ValueError("Texture conversion timeout must be positive.")
    output.mkdir(parents=True, exist_ok=True)
    iterator = source.rglob("*") if recursive else source.iterdir()
    output_resolved = output.resolve()
    files = sorted(p for p in iterator if p.is_file() and p.suffix.lower() in {".paa", ".png"}
                   and output_resolved not in p.resolve().parents)
    converted, failures = [], []
    for index, item in enumerate(files, start=1):
        extension = ".png" if item.suffix.lower() == ".paa" else ".paa"
        relative_parent = item.parent.relative_to(source) if recursive else Path()
        destination = output / relative_parent / (item.stem + extension)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.unlink(missing_ok=True)
        command = [str(tool), "--convert", "--input", str(item),
                   "--output", str(destination), "--format", "Auto"]
        if log:
            log(f"Texture conversion {index}/{len(files)}: {item.name}")
        try:
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=timeout, check=False)
        except subprocess.TimeoutExpired:
            failures.append({"input": str(item), "error": f"Timed out after {timeout} seconds"})
            continue
        if not destination.is_file() or destination.stat().st_size == 0:
            failures.append({
                "input": str(item), "return_code": result.returncode,
                "stdout": result.stdout[-2000:], "stderr": result.stderr[-2000:],
                "error": "Converter failed or did not create the output file."
            })
            continue
        converted.append({"input": str(item), "output": str(destination),
                          "process_return_code": result.returncode,
                          "return_code_warning": result.returncode != 0})
    if failures:
        raise RuntimeError(f"Texture conversion failed for {len(failures)} of {len(files)} files: {failures[0]}")
    return {"status": "converted", "count": len(converted), "files": converted,
            "output_directory": str(output), "recursive": bool(recursive)}
