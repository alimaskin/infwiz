"""Валидация документов и согласованности списков полей (ADR-001)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from ai_inference_wizard.models import (
    ArtifactKind,
    FrameworkSchemaDocument,
    ImportedProfileDocument,
    PresetDocument,
    ProfileDocument,
)

_MANIFEST_FRAMEWORK_REQUIRED = frozenset(
    {"schema_version", "framework", "entrypoint", "field_defs", "command_map"}
)


@dataclass
class ValidationResult:
    ok: bool
    kind: ArtifactKind | None = None
    errors: list[str] = field(default_factory=list)
    document: Any = None


def _format_pydantic_errors(exc: ValidationError) -> list[str]:
    lines: list[str] = []
    for err in exc.errors():
        loc = ".".join(str(x) for x in err["loc"]) if err["loc"] else "(root)"
        msg = err.get("msg", "")
        lines.append(f"{loc}: {msg}")
    return lines


def detect_kind(data: Any) -> ArtifactKind | None:
    if not isinstance(data, dict):
        return None
    t = data.get("type")
    if t == "preset":
        return ArtifactKind.preset
    if t == "profile":
        return ArtifactKind.profile
    if t == "imported_profile":
        return ArtifactKind.imported_profile
    if _MANIFEST_FRAMEWORK_REQUIRED.issubset(data.keys()):
        return ArtifactKind.framework_schema
    return None


def validate_framework_schema_lists(fs: FrameworkSchemaDocument) -> list[str]:
    """Проверка ADR-001: basic/advanced ссылаются только на field_defs; без пересечений."""
    errors: list[str] = []
    defined = set(fs.field_defs.keys())
    basic = list(fs.basic_fields or [])
    advanced = list(fs.advanced_fields or [])

    for name in basic:
        if name not in defined:
            errors.append(f"basic_fields: неизвестное поле {name!r} (нет в field_defs)")
    for name in advanced:
        if name not in defined:
            errors.append(f"advanced_fields: неизвестное поле {name!r} (нет в field_defs)")

    overlap = set(basic) & set(advanced)
    if overlap:
        errors.append(
            "basic_fields и advanced_fields пересекаются: "
            + ", ".join(sorted(overlap))
        )
    return errors


def validate_manifest_framework_keys(data: dict[str, Any]) -> list[str]:
    missing = sorted(_MANIFEST_FRAMEWORK_REQUIRED - set(data.keys()))
    if missing:
        return [f"отсутствуют обязательные ключи framework schema: {', '.join(missing)}"]
    return []


def validate_framework_schema(data: dict[str, Any]) -> ValidationResult:
    extra = validate_manifest_framework_keys(data)
    if extra:
        return ValidationResult(ok=False, kind=ArtifactKind.framework_schema, errors=extra)

    try:
        doc = FrameworkSchemaDocument.model_validate(data)
    except ValidationError as e:
        return ValidationResult(
            ok=False,
            kind=ArtifactKind.framework_schema,
            errors=_format_pydantic_errors(e),
        )

    list_errors = validate_framework_schema_lists(doc)
    if list_errors:
        return ValidationResult(
            ok=False,
            kind=ArtifactKind.framework_schema,
            errors=list_errors,
        )
    return ValidationResult(ok=True, kind=ArtifactKind.framework_schema, document=doc)


def validate_document(data: Any) -> ValidationResult:
    if not isinstance(data, dict):
        return ValidationResult(ok=False, errors=["корень документа должен быть объектом YAML"])

    kind = detect_kind(data)
    if kind is None:
        return ValidationResult(
            ok=False,
            errors=[
                "не удалось определить тип: ожидается type=preset|profile|imported_profile "
                "или набор ключей framework schema (entrypoint, field_defs, command_map)"
            ],
        )

    if kind == ArtifactKind.framework_schema:
        return validate_framework_schema(data)

    try:
        if kind == ArtifactKind.preset:
            doc = PresetDocument.model_validate(data)
        elif kind == ArtifactKind.profile:
            doc = ProfileDocument.model_validate(data)
        elif kind == ArtifactKind.imported_profile:
            doc = ImportedProfileDocument.model_validate(data)
        else:
            return ValidationResult(ok=False, errors=[f"неподдерживаемый kind: {kind}"])
    except ValidationError as e:
        return ValidationResult(ok=False, kind=kind, errors=_format_pydantic_errors(e))

    return ValidationResult(ok=True, kind=kind, document=doc)
