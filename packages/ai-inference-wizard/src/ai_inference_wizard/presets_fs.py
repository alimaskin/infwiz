"""Чтение и запись preset-файлов."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ai_inference_wizard.config import FrameworkName, presets_dir
from ai_inference_wizard.models import ArtifactKind
from ai_inference_wizard.validate import ValidationResult, validate_document


def list_preset_paths(framework: FrameworkName, root: Path | None = None) -> list[Path]:
    """Список ``*.yaml`` в ``presets/<framework>/``."""
    d = presets_dir(framework, root)
    if not d.is_dir():
        return []
    out = sorted(d.glob("*.yaml"), key=lambda p: p.name.lower())
    return [p for p in out if p.is_file()]


def load_preset_document(path: Path) -> Any:
    return yaml.safe_load(path.read_bytes())


def load_validated_preset(path: Path) -> tuple[dict[str, Any], ValidationResult]:
    data = load_preset_document(path)
    result = validate_document(data)
    if not result.ok:
        return data, result
    if result.kind != ArtifactKind.preset:
        return data, ValidationResult(
            ok=False,
            errors=[f"ожидался preset (type: preset), получено: {result.kind!r}"],
        )
    return data, result


def save_preset(path: Path, data: dict[str, Any]) -> None:
    """Атомарная запись preset YAML."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = yaml.safe_dump(
        data,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    )
    tmp = path.with_name(path.name + ".tmp")
    try:
        tmp.write_text(text, encoding="utf-8", newline="\n")
        tmp.replace(path)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
