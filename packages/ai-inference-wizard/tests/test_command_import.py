"""Разбор вставленной команды (фаза 5)."""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml
from typer.testing import CliRunner

from ai_inference_wizard.cli import app
from ai_inference_wizard.command_import import parse_pasted_command
from ai_inference_wizard.models import FrameworkSchemaDocument

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_parse_imported_guide_qwen_matches_fixture() -> None:
    data = yaml.safe_load((FIXTURES / "imported-vllm.yaml").read_text(encoding="utf-8"))
    src = data["source_command"]
    raw_fw = yaml.safe_load((FIXTURES / "vllm.framework.yaml").read_text(encoding="utf-8"))
    schema = FrameworkSchemaDocument.model_validate(raw_fw)

    parsed = parse_pasted_command(src, schema, "vllm")

    assert parsed.values == data["values"]
    assert parsed.parse_status == data["parse_status"]


def test_preview_imported_profile(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    (root / "frameworks").mkdir(parents=True)
    (root / "profiles" / "vllm").mkdir(parents=True)
    shutil.copy(FIXTURES / "vllm.framework.yaml", root / "frameworks" / "vllm.yaml")
    shutil.copy(FIXTURES / "sglang.framework.yaml", root / "frameworks" / "sglang.yaml")
    shutil.copy(FIXTURES / "imported-vllm.yaml", root / "profiles" / "vllm" / "imported-guide-qwen.yaml")

    runner = CliRunner()
    r = runner.invoke(
        app,
        ["preview", "vllm", "imported-guide-qwen", "--config-root", str(root)],
    )
    assert r.exit_code == 0
    assert "vllm serve" in r.output
    assert "CUDA_VISIBLE_DEVICES=0,1,2,3" in r.output
