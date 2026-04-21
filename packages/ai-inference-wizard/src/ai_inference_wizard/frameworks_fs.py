"""Загрузка framework schema с диска."""

from __future__ import annotations

from pathlib import Path

from ai_inference_wizard.config import FrameworkName, framework_schema_path
from ai_inference_wizard.load import load_yaml_file
from ai_inference_wizard.models import FrameworkSchemaDocument
from ai_inference_wizard.validate import validate_framework_schema


def load_framework_schema(
    framework: FrameworkName,
    root: Path | None = None,
) -> FrameworkSchemaDocument:
    path = framework_schema_path(framework, root)
    data = load_yaml_file(path)
    result = validate_framework_schema(data)
    if not result.ok or result.document is None:
        err = "; ".join(result.errors) if result.errors else "неизвестная ошибка"
        raise ValueError(f"невалидная схема {path}: {err}")
    return result.document
