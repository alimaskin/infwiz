"""Тесты валидации без GPU и без серверной среды (только YAML + Pydantic)."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_inference_wizard import load_yaml_file, validate_document
from ai_inference_wizard.models import ArtifactKind
from ai_inference_wizard.validate import validate_framework_schema

FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.mark.parametrize(
    "name",
    [
        "vllm.framework.yaml",
        "sglang.framework.yaml",
        "preset-vllm.yaml",
        "profile-vllm.yaml",
        "imported-vllm.yaml",
    ],
)
def test_fixtures_validate(name: str) -> None:
    path = FIXTURES / name
    data = load_yaml_file(path)
    result = validate_document(data)
    assert result.ok, result.errors


def test_framework_overlap_errors() -> None:
    data = load_yaml_file(FIXTURES / "bad-framework-overlap.yaml")
    result = validate_framework_schema(data)
    assert not result.ok
    assert any("пересекаются" in e for e in result.errors)


def test_framework_unknown_basic_field() -> None:
    data = load_yaml_file(FIXTURES / "bad-framework-unknown-field.yaml")
    result = validate_framework_schema(data)
    assert not result.ok
    assert any("ghost_field" in e for e in result.errors)


def test_preset_rejects_unknown_keys() -> None:
    data = load_yaml_file(FIXTURES / "bad-preset-extra-key.yaml")
    result = validate_document(data)
    assert not result.ok
    assert result.kind == ArtifactKind.preset or result.kind is None


def test_detect_kind_framework() -> None:
    data = load_yaml_file(FIXTURES / "vllm.framework.yaml")
    result = validate_document(data)
    assert result.kind == ArtifactKind.framework_schema
