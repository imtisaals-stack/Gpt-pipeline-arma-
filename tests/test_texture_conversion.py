import subprocess

import pytest

from armaforge.modules.texture_conversion import convert_texture_directory


def test_texture_converter_runs_paa_and_png_jobs(tmp_path, monkeypatch):
    tool = tmp_path / "PAA_to_PNG.exe"
    tool.touch()
    source = tmp_path / "source"
    source.mkdir()
    (source / "diffuse.paa").write_bytes(b"PAA")
    (source / "normal.png").write_bytes(b"PNG")
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        output = command[command.index("--output") + 1]
        with open(output, "wb") as handle:
            handle.write(b"converted")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("armaforge.modules.texture_conversion.subprocess.run", fake_run)
    result = convert_texture_directory(tool, source, tmp_path / "out")
    assert result["count"] == 2
    assert (tmp_path / "out" / "diffuse.png").is_file()
    assert (tmp_path / "out" / "normal.paa").is_file()
    assert len(calls) == 2


def test_texture_converter_preserves_recursive_directories(tmp_path, monkeypatch):
    tool = tmp_path / "converter.exe"
    tool.touch()
    source = tmp_path / "source"
    nested = source / "weapons" / "rifle"
    nested.mkdir(parents=True)
    (nested / "body.paa").write_bytes(b"PAA")

    def fake_run(command, **kwargs):
        output = command[command.index("--output") + 1]
        open(output, "wb").write(b"PNG")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr("armaforge.modules.texture_conversion.subprocess.run", fake_run)
    result = convert_texture_directory(tool, source, tmp_path / "out", recursive=True)
    assert result["count"] == 1
    assert (tmp_path / "out" / "weapons" / "rifle" / "body.png").is_file()


def test_texture_converter_rejects_missing_tool(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    with pytest.raises(FileNotFoundError):
        convert_texture_directory(tmp_path / "missing.exe", source, tmp_path / "out")


def test_texture_converter_rejects_nonzero_exit_even_if_output_exists(tmp_path, monkeypatch):
    tool = tmp_path / "converter.exe"
    tool.touch()
    source = tmp_path / "source"
    source.mkdir()
    (source / "body.paa").write_bytes(b"PAA")

    def fake_run(command, **kwargs):
        output = command[command.index("--output") + 1]
        open(output, "wb").write(b"partial")
        return subprocess.CompletedProcess(command, 2, "", "conversion failed")

    monkeypatch.setattr("armaforge.modules.texture_conversion.subprocess.run", fake_run)
    with pytest.raises(RuntimeError, match="Texture conversion failed"):
        convert_texture_directory(tool, source, tmp_path / "out")
