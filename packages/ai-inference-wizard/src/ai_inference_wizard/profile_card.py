"""Краткая карточка профиля для CLI (фаза 7): человекочитаемые поля по field_defs."""

from __future__ import annotations

from typing import Any

from ai_inference_wizard.field_values import format_value_for_display
from ai_inference_wizard.launch import LaunchSpec
from ai_inference_wizard.models import FrameworkSchemaDocument


def _label(field_defs: dict[str, Any], field_name: str) -> str:
    fd = field_defs.get(field_name) or {}
    if isinstance(fd, dict) and fd.get("label"):
        return str(fd["label"])
    return field_name


def _format_scalar_for_card(
    field_name: str,
    field_def: dict[str, Any],
    value: Any,
) -> str:
    if field_def.get("secret"):
        if value is None or value == "":
            return "нет"
        return "установлен"
    t = field_def.get("type")
    if t == "enum" and isinstance(value, str):
        return value
    return format_value_for_display(value)


def format_profile_card(
    schema: FrameworkSchemaDocument,
    document: dict[str, Any],
    spec: LaunchSpec,
) -> str:
    """
    Текст карточки: имя, тип, основные поля из basic_fields (по схеме), env (HF), сервис.
    """
    lines: list[str] = []
    name = document.get("name") or "—"
    doc_type = document.get("type") or "profile"
    lines.append(f"Профиль: {name}")
    lines.append("-----------------------------------------")

    lines.append(f"{'Фреймворк:':<18} {schema.display_name}")
    lines.append(f"{'Тип:':<18} {doc_type}")

    if doc_type == "imported_profile":
        src = document.get("source_command") or ""
        if isinstance(src, str) and src.strip():
            preview = src.strip().replace("\n", " ")
            if len(preview) > 72:
                preview = preview[:69] + "..."
            lines.append(f"Импорт (фрагмент): {preview}")

    values = document.get("values")
    if not isinstance(values, dict):
        values = {}
    field_defs = schema.field_defs or {}

    for fname in schema.basic_fields or []:
        if fname in ("extra_env", "extra_args"):
            continue
        if fname not in values:
            continue
        fd = field_defs.get(fname) if isinstance(field_defs.get(fname), dict) else {}
        label = _label(field_defs, fname)
        raw = values[fname]
        text = _format_scalar_for_card(fname, fd, raw)
        lines.append(f"{label + ':':<18} {text}")

    hf = spec.env.get("HF_HOME")
    if hf:
        lines.append(f"{'HF cache:':<18} {hf}")

    rt = document.get("runtime") or {}
    if isinstance(rt, dict):
        un = (rt.get("systemd_unit_name") or "").strip()
        if un:
            lines.append(f"{'systemd unit:':<18} {un}")
        urls = rt.get("bind_urls")
        if isinstance(urls, list) and urls:
            u0 = str(urls[0])
            if len(urls) > 1:
                u0 = f"{u0} (+{len(urls) - 1})"
            lines.append(f"{'bind URLs:':<18} {u0}")

    lines.append("-----------------------------------------")
    return "\n".join(lines)
