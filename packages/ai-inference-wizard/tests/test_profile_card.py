"""Карточка профиля (фаза 7)."""

from __future__ import annotations

from pathlib import Path

from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.launch import build_launch_spec
from ai_inference_wizard.load import load_yaml_file
from ai_inference_wizard.profile_card import format_profile_card

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_profile_card_vllm_fixture(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    (root / "frameworks").mkdir(parents=True)
    (root / "profiles" / "vllm").mkdir(parents=True)
    import shutil

    shutil.copy(FIXTURES / "vllm.framework.yaml", root / "frameworks" / "vllm.yaml")
    shutil.copy(FIXTURES / "profile-vllm.yaml", root / "profiles" / "vllm" / "qwen-prod-4gpu.yaml")

    schema = load_framework_schema("vllm", root)
    doc = load_yaml_file(root / "profiles" / "vllm" / "qwen-prod-4gpu.yaml")
    spec = build_launch_spec(schema, doc["values"])
    text = format_profile_card(schema, doc, spec)
    assert "qwen-prod-4gpu" in text
    assert "vLLM" in text
    assert "Qwen/Qwen3-0.6B" in text or "Model" in text
    assert "8000" in text
    assert "установлен" in text  # api_key secret
    assert "vllm-qwen-prod-4gpu.service" in text
    assert "/srv/ai/hf-cache" in text
