"""CLI: help и preview."""

from __future__ import annotations

import shutil
from pathlib import Path

from typer.testing import CliRunner

from ai_inference_wizard.cli import app

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _make_config_tree(target: Path) -> None:
    root = target / "configs"
    (root / "frameworks").mkdir(parents=True)
    (root / "profiles" / "vllm").mkdir(parents=True)
    shutil.copy(FIXTURES / "vllm.framework.yaml", root / "frameworks" / "vllm.yaml")
    shutil.copy(FIXTURES / "profile-vllm.yaml", root / "profiles" / "vllm" / "profile-vllm.yaml")


def test_cli_help() -> None:
    runner = CliRunner()
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    assert "preview" in r.output


def test_preview_command(tmp_path: Path) -> None:
    _make_config_tree(tmp_path)
    root = tmp_path / "configs"
    runner = CliRunner()
    r = runner.invoke(
        app,
        ["preview", "vllm", "profile-vllm", "--config-root", str(root)],
    )
    assert r.exit_code == 0
    assert "vllm serve" in r.output
    assert "CUDA_VISIBLE_DEVICES=0,1,2,3" in r.output


def test_dry_run_same_as_preview(tmp_path: Path) -> None:
    _make_config_tree(tmp_path)
    root = tmp_path / "configs"
    runner = CliRunner()
    a = runner.invoke(app, ["preview", "vllm", "profile-vllm", "--config-root", str(root)])
    b = runner.invoke(app, ["dry-run", "vllm", "profile-vllm", "--config-root", str(root)])
    assert a.exit_code == 0 and b.exit_code == 0
    assert a.output == b.output
