"""Чтение и запись файлов профилей на диске."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from ai_inference_wizard.config import FrameworkName, profiles_dir
from ai_inference_wizard.models import ArtifactKind
from ai_inference_wizard.validate import ValidationResult, validate_document


def resolve_profile_path(framework: FrameworkName, stem: str, root: Path | None = None) -> Path:
    """Путь к YAML профиля по stem; ``ValueError`` если файла нет."""
    d = profiles_dir(framework, root)
    cand = d / f"{stem}.yaml"
    if cand.is_file():
        return cand.resolve()
    alt = d / stem
    if alt.is_file():
        return alt.resolve()
    names = [p.stem for p in list_profile_paths(framework, root)]
    raise ValueError(
        f"профиль {stem!r} не найден в {d}. Доступны: {names or '(пусто)'}"
    )


def list_profile_paths(framework: FrameworkName, root: Path | None = None) -> list[Path]:
    """Список ``*.yaml`` в ``profiles/<framework>/``, по имени файла."""
    d = profiles_dir(framework, root)
    if not d.is_dir():
        return []
    out = sorted(d.glob("*.yaml"), key=lambda p: p.name.lower())
    return [p for p in out if p.is_file()]


def load_profile_document(path: Path) -> Any:
    """Сырой YAML профиля."""
    return yaml.safe_load(path.read_bytes())


def load_validated_profile(path: Path) -> tuple[dict[str, Any], ValidationResult]:
    """Загрузка и валидация: документ должен быть ``type: profile``."""
    data = load_profile_document(path)
    result = validate_document(data)
    if not result.ok:
        return data, result
    if result.kind != ArtifactKind.profile:
        return data, ValidationResult(
            ok=False,
            errors=[f"ожидался профиль (type: profile), получено: {result.kind!r}"],
        )
    return data, result


def load_validated_profile_any(path: Path) -> tuple[dict[str, Any], ValidationResult]:
    """Профиль или ``imported_profile`` (для предпросмотра и редактирования values)."""
    data = load_profile_document(path)
    result = validate_document(data)
    if not result.ok:
        return data, result
    if result.kind not in (ArtifactKind.profile, ArtifactKind.imported_profile):
        return data, ValidationResult(
            ok=False,
            errors=[
                f"ожидался profile или imported_profile, получено: {result.kind!r}"
            ],
        )
    return data, result


def save_profile(path: Path, data: dict[str, Any]) -> None:
    """Атомарная запись YAML (файл ``.tmp`` в том же каталоге + replace)."""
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
