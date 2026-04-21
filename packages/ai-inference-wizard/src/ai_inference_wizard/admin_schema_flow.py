"""Админ-режим: перенос полей между basic_fields и advanced_fields в frameworks/*.yaml (фаза 7)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Callable

import yaml

from ai_inference_wizard.config import FrameworkName, framework_schema_path
from ai_inference_wizard.validate import validate_framework_schema

InputFn = Callable[[str], str]
EchoFn = Callable[[str], None]


def _pick_framework(input_fn: InputFn, echo: EchoFn) -> FrameworkName | None:
    echo("Фреймворк:\n  1) vLLM\n  2) SGLang\n  0) Отмена")
    ch = input_fn("> ").strip()
    if ch == "1":
        return "vllm"
    if ch == "2":
        return "sglang"
    return None


def _load_raw(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("ожидался YAML-объект в корне")
    return data


def _save_raw(path: Path, data: dict[str, Any]) -> None:
    text = yaml.safe_dump(
        data,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    )
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def move_field(
    data: dict[str, Any],
    field: str,
    *,
    to_basic: bool,
) -> None:
    """Переносит поле между списками; поле должно быть в ``field_defs``."""
    fds = data.get("field_defs") or {}
    if not isinstance(fds, dict) or field not in fds:
        raise ValueError(f"поле {field!r} отсутствует в field_defs")
    if field in ("extra_env", "extra_args"):
        raise ValueError("extra_env/extra_args нельзя переносить таким способом")

    basic = list(data.get("basic_fields") or [])
    advanced = list(data.get("advanced_fields") or [])

    if to_basic:
        if field in advanced:
            advanced.remove(field)
        if field not in basic:
            basic.append(field)
    else:
        if field in basic:
            basic.remove(field)
        if field not in advanced:
            advanced.append(field)

    data["basic_fields"] = basic
    data["advanced_fields"] = advanced


def run_admin_schema_flow(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
    framework: FrameworkName | None = None,
) -> None:
    fw = framework if framework is not None else _pick_framework(input_fn, echo)
    if fw is None:
        return
    path = framework_schema_path(fw, root)
    if not path.is_file():
        echo(f"Файл схемы не найден: {path}", err=True)
        return

    while True:
        try:
            data = _load_raw(path)
        except Exception as e:
            echo(f"Чтение: {e}", err=True)
            return

        basic = list(data.get("basic_fields") or [])
        adv = list(data.get("advanced_fields") or [])
        echo(
            f"\nУправление схемой: {fw}\n"
            f"Файл: {path}\n"
            "  1) Показать basic_fields\n"
            "  2) Показать advanced_fields\n"
            "  3) Перенести поле в basic\n"
            "  4) Перенести поле в advanced\n"
            "  0) Назад"
        )
        ch = input_fn("> ").strip()
        if ch == "0":
            return
        if ch == "1":
            echo("basic_fields:\n  " + "\n  ".join(basic) if basic else "(пусто)")
        elif ch == "2":
            echo("advanced_fields:\n  " + "\n  ".join(adv) if adv else "(пусто)")
        elif ch in ("3", "4"):
            to_basic = ch == "3"
            field = input_fn("Имя поля> ").strip()
            if not field:
                echo("Пусто.")
                continue
            try:
                move_field(data, field, to_basic=to_basic)
            except ValueError as e:
                echo(str(e), err=True)
                continue
            bak = path.with_suffix(path.suffix + ".bak")
            try:
                shutil.copy2(path, bak)
            except OSError as e:
                echo(f"Резервная копия: {e}", err=True)
                continue
            vr = validate_framework_schema(data)
            if not vr.ok or vr.document is None:
                echo("Валидация после изменения: " + "; ".join(vr.errors or []), err=True)
                continue
            try:
                _save_raw(path, data)
            except OSError as e:
                echo(f"Запись: {e}", err=True)
                continue
            echo(f"Сохранено. Резервная копия: {bak}")
        else:
            echo("Неверный выбор.")
