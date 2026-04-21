"""Сборка команды и env без GPU (golden)."""

from __future__ import annotations

from pathlib import Path

from ai_inference_wizard.load import load_yaml_file
from ai_inference_wizard.models import FrameworkSchemaDocument
from ai_inference_wizard.launch import (
    build_launch_spec,
    format_launch_normalized,
    format_preview_text,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN = Path(__file__).resolve().parent / "golden"


def _read_golden(name: str) -> str:
    return (GOLDEN / name).read_text(encoding="utf-8").strip().replace("\r\n", "\n")


def test_golden_vllm_profile() -> None:
    fs = FrameworkSchemaDocument.model_validate(load_yaml_file(FIXTURES / "vllm.framework.yaml"))
    prof = load_yaml_file(FIXTURES / "profile-vllm.yaml")
    spec = build_launch_spec(fs, prof["values"])
    got = format_launch_normalized(spec).strip().replace("\r\n", "\n")
    assert got == _read_golden("vllm-profile-qwen-prod-4gpu.txt")


def test_golden_sglang_profile() -> None:
    fs = FrameworkSchemaDocument.model_validate(load_yaml_file(FIXTURES / "sglang.framework.yaml"))
    prof = load_yaml_file(FIXTURES / "profile-sglang.yaml")
    spec = build_launch_spec(fs, prof["values"])
    got = format_launch_normalized(spec).strip().replace("\r\n", "\n")
    assert got == _read_golden("sglang-profile-qwen-dev-1gpu.txt")


def test_vllm_without_api_key_omits_flag() -> None:
    fs = FrameworkSchemaDocument.model_validate(load_yaml_file(FIXTURES / "vllm.framework.yaml"))
    prof = load_yaml_file(FIXTURES / "profile-vllm.yaml")
    vals = dict(prof["values"])
    del vals["api_key"]
    spec = build_launch_spec(fs, vals)
    joined = " ".join(spec.argv)
    assert "--api-key" not in joined


def test_vllm_extra_args_appended() -> None:
    fs = FrameworkSchemaDocument.model_validate(load_yaml_file(FIXTURES / "vllm.framework.yaml"))
    prof = load_yaml_file(FIXTURES / "profile-vllm.yaml")
    vals = dict(prof["values"])
    vals["extra_args"] = ["--foo", "bar"]
    spec = build_launch_spec(fs, vals)
    assert spec.argv[-2:] == ["--foo", "bar"]


def test_format_preview_contains_command() -> None:
    fs = FrameworkSchemaDocument.model_validate(load_yaml_file(FIXTURES / "vllm.framework.yaml"))
    prof = load_yaml_file(FIXTURES / "profile-vllm.yaml")
    spec = build_launch_spec(fs, prof["values"])
    text = format_preview_text(spec)
    assert "Итоговая команда" in text
    assert "vllm serve" in text
    assert "CUDA_VISIBLE_DEVICES=0,1,2,3" in text
