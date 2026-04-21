"""Парсинг и форматирование значений полей по ``field_defs`` (без хардкода имён)."""

from __future__ import annotations

import re
from typing import Any


def format_value_for_display(value: Any) -> str:
    if isinstance(value, list):
        return ", ".join(str(x) for x in value)
    return str(value)


def parse_field_input(field_name: str, field_def: dict[str, Any], raw: str) -> Any:
    """Разбор строки ввода в значение поля. Пустая строка для optional — пропуск (исключение)."""
    raw_stripped = raw.strip()
    t = field_def.get("type")
    optional = bool(field_def.get("optional"))

    if raw_stripped == "":
        if optional:
            raise ValueError("__skip__")
        raise ValueError(f"поле {field_name!r} обязательно")

    if t == "string":
        return raw_stripped
    if t == "int":
        return int(raw_stripped, 10)
    if t == "float":
        return float(raw_stripped)
    if t == "bool":
        low = raw_stripped.lower()
        if low in ("1", "true", "yes", "y", "да"):
            return True
        if low in ("0", "false", "no", "n", "нет"):
            return False
        raise ValueError("ожидается true/false")
    if t == "enum":
        # host_mode: ключи в field_def["values"]
        values = field_def.get("values") or {}
        if raw_stripped not in values:
            keys = ", ".join(sorted(values.keys()))
            raise ValueError(f"ожидается один из: {keys}")
        return raw_stripped
    if t == "gpu_list":
        return _parse_gpu_list(raw_stripped)
    if t == "dict":
        raise ValueError("поле типа dict редактируется в разделе extra_env")
    if t == "list":
        raise ValueError("поле типа list редактируется в разделе extra_args")

    return raw_stripped


def _parse_gpu_list(raw: str) -> list[int]:
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        inner = raw[1:-1].strip()
        if not inner:
            return []
        parts = [p.strip() for p in inner.split(",")]
        return [int(p, 10) for p in parts if p]
    parts = re.split(r"[\s,]+", raw)
    return [int(p, 10) for p in parts if p]


def field_names_for_section(
    schema: Any,
    section: str,
) -> list[str]:
    """section: ``basic`` | ``advanced`` | ``all_fields`` (все из field_defs кроме extra_*)."""
    basic = list(schema.basic_fields or [])
    adv = list(schema.advanced_fields or [])
    if section == "basic":
        return [x for x in basic if x not in ("extra_env", "extra_args")]
    if section == "advanced":
        return [x for x in adv if x not in ("extra_env", "extra_args")]
    if section == "all_scalar":
        fd = schema.field_defs or {}
        return [k for k in fd.keys() if k not in ("extra_env", "extra_args")]
    raise ValueError(f"неизвестная секция: {section}")
