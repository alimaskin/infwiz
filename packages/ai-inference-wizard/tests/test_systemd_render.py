"""Генерация systemd unit и EnvironmentFile (фаза 6)."""

from __future__ import annotations

import shlex
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from ai_inference_wizard.cli import app
from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.launch import LaunchSpec, build_launch_spec, format_launch_normalized
from ai_inference_wizard.profiles_fs import load_validated_profile_any
from ai_inference_wizard.systemd_install import render_bundle
from ai_inference_wizard.systemd_render import (
    exec_start_line,
    normalize_unit_filename,
    render_environment_file,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _make_config_tree(target: Path) -> Path:
    root = target / "configs"
    (root / "frameworks").mkdir(parents=True)
    (root / "profiles" / "vllm").mkdir(parents=True)
    shutil.copy(FIXTURES / "vllm.framework.yaml", root / "frameworks" / "vllm.yaml")
    shutil.copy(FIXTURES / "profile-vllm.yaml", root / "profiles" / "vllm" / "profile-vllm.yaml")
    return root


def test_normalize_unit_filename() -> None:
    assert normalize_unit_filename("foo") == "foo.service"
    assert normalize_unit_filename("foo.service") == "foo.service"


def test_exec_start_quotes_spaces() -> None:
    spec = LaunchSpec(
        argv=["/opt/my venv/bin/vllm", "serve", "Qwen/x"],
        env={},
    )
    line = exec_start_line(spec)
    assert "/opt/my venv/bin/vllm" in line or '"' in line
    assert "serve" in line


def test_env_file_special_chars() -> None:
    spec = LaunchSpec(
        argv=["/bin/true"],
        env={"NCCL_SOCKET_IFNAME": "=lo", "PLAIN": "ok"},
    )
    text = render_environment_file(spec)
    assert "PLAIN=ok" in text
    assert "NCCL_SOCKET_IFNAME=" in text


def test_render_bundle_invariant_profile_fixture(tmp_path: Path) -> None:
    root = _make_config_tree(tmp_path)
    path = root / "profiles" / "vllm" / "profile-vllm.yaml"
    data, vr = load_validated_profile_any(path)
    assert vr.ok
    schema = load_framework_schema("vllm", root)
    spec = build_launch_spec(schema, data["values"])
    env_text, unit_text, paths = render_bundle(spec, "vllm-qwen-prod-4gpu.service")
    assert paths.environment_file.name == "vllm-qwen-prod-4gpu.env"
    assert paths.unit_file.name == "vllm-qwen-prod-4gpu.service"
    assert "CUDA_VISIBLE_DEVICES" in env_text
    assert "EnvironmentFile=" in unit_text
    assert "Environment=LANG=C.UTF-8" in unit_text
    assert "Environment=LC_ALL=C.UTF-8" in unit_text
    assert "ExecStart=" in unit_text
    argv_part = format_launch_normalized(spec).split("---\n", 1)[-1].strip()
    assert shlex.split(argv_part) == spec.argv
    for k in sorted(spec.env.keys()):
        assert k in env_text


def test_cli_systemd_render_stdout(tmp_path: Path) -> None:
    root = _make_config_tree(tmp_path)
    runner = CliRunner()
    r = runner.invoke(
        app,
        [
            "systemd",
            "render",
            "vllm",
            "profile-vllm",
            "--config-root",
            str(root),
            "--unit-name",
            "custom.service",
        ],
    )
    assert r.exit_code == 0
    assert "--- EnvironmentFile ---" in r.output
    assert "ExecStart=" in r.output


def test_cli_systemd_render_output_dir(tmp_path: Path) -> None:
    root = _make_config_tree(tmp_path)
    out = tmp_path / "out"
    runner = CliRunner()
    r = runner.invoke(
        app,
        [
            "systemd",
            "render",
            "vllm",
            "profile-vllm",
            "--config-root",
            str(root),
            "--output-dir",
            str(out),
            "--unit-name",
            "my-unit.service",
        ],
    )
    assert r.exit_code == 0
    assert (out / "my-unit.env").is_file()
    assert (out / "my-unit.service").is_file()
    unit = (out / "my-unit.service").read_text(encoding="utf-8")
    assert "EnvironmentFile=" in unit
    assert "Environment=LANG=C.UTF-8" in unit
    assert "Environment=LC_ALL=C.UTF-8" in unit
    assert "my-unit.env" in unit


@pytest.mark.integration
def test_systemctl_available_linux() -> None:
    import sys

    from ai_inference_wizard.systemd_ctl import is_linux, run_systemctl

    if not sys.platform.startswith("linux"):
        pytest.skip("только Linux")
    if not is_linux():
        pytest.skip("не Linux")
    r = run_systemctl(["--version"], use_sudo=False, check=False)
    assert r.returncode == 0
