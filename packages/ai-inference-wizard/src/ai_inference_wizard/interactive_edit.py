"""Интерактивное редактирование values и диалог сохранения (FR-24, FR-25)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from ai_inference_wizard.config import FrameworkName, presets_dir, profiles_dir
from ai_inference_wizard.field_values import (
    field_names_for_section,
    format_value_for_display,
    parse_field_input,
)
from ai_inference_wizard.models import FrameworkSchemaDocument

EchoFn = Callable[[str], None]
InputFn = Callable[[str], str]


def _maybe_tensor_parallel_hint(values: dict[str, Any], fname: str, echo: EchoFn) -> None:
    if fname not in ("gpus", "tensor_parallel_size"):
        return
    gpus = values.get("gpus")
    tp = values.get("tensor_parallel_size")
    if not isinstance(gpus, list) or not gpus:
        return
    if tp is None:
        return
    try:
        n = int(tp)
    except (TypeError, ValueError):
        return
    if len(gpus) != n:
        echo(
            f"Подсказка: число GPU ({len(gpus)}) не совпадает с tensor_parallel_size ({n}); "
            "часто TP = числу GPU."
        )


class SaveAction(str, Enum):
    overwrite = "overwrite"
    new_profile = "new_profile"
    new_preset = "new_preset"
    cancel = "cancel"


@dataclass
class SaveDialogResult:
    action: SaveAction
    target_path: Path | None = None


def edit_scalar_section(
    values: dict[str, Any],
    schema: FrameworkSchemaDocument,
    section: str,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Редактирование полей одной секции ``basic`` или ``advanced``."""
    fd = schema.field_defs or {}
    names = field_names_for_section(schema, section)
    if not names:
        echo(f"(нет полей в секции {section})")
        return
    echo(f"\n--- {section.upper()} ---")
    for fname in names:
        spec = fd.get(fname)
        if not isinstance(spec, dict):
            continue
        t = spec.get("type")
        if t in ("dict", "list"):
            continue
        cur = values.get(fname)
        opt = bool(spec.get("optional"))
        hint = spec.get("label", fname)
        ex = spec.get("example")
        ex_s = f" пример: {ex!r}" if ex is not None else ""
        echo(f"{hint} ({fname}) = {format_value_for_display(cur)}{ex_s}")
        if opt:
            echo("  [Enter — оставить / пропустить]")
        line = input_fn("> ")
        if line == "" and opt:
            continue
        try:
            values[fname] = parse_field_input(fname, spec, line if line != "" else " ")
            _maybe_tensor_parallel_hint(values, fname, echo)
        except ValueError as e:
            if str(e) == "__skip__":
                continue
            echo(f"Ошибка: {e}. Повторите.")
            line2 = input_fn("> ")
            values[fname] = parse_field_input(fname, spec, line2 if line2 else " ")
            _maybe_tensor_parallel_hint(values, fname, echo)


def edit_runtime_section(
    document: dict[str, Any],
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Минимальное редактирование ``runtime`` на верхнем уровне профиля."""
    rt = document.setdefault("runtime", {})
    if not isinstance(rt, dict):
        rt = {}
        document["runtime"] = rt
    echo("\n--- RUNTIME (сервис) ---")
    en = rt.get("enabled", False)
    echo(f"enabled = {en} (true/false)")
    line = input_fn("> ").strip().lower()
    if line in ("true", "1", "yes", "да"):
        rt["enabled"] = True
    elif line in ("false", "0", "no", "нет"):
        rt["enabled"] = False
    un = rt.get("systemd_unit_name") or ""
    echo(f"systemd_unit_name = {un!r} (пусто — не менять)")
    line = input_fn("> ").strip()
    if line:
        rt["systemd_unit_name"] = line


def edit_extra_args(
    values: dict[str, Any],
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    xs = values.setdefault("extra_args", [])
    if not isinstance(xs, list):
        xs = []
        values["extra_args"] = xs
    while True:
        echo("\n--- EXTRA_ARGS ---")
        for i, tok in enumerate(xs):
            echo(f"  {i}) {tok!r}")
        echo("  a) добавить токен\n  d) удалить по номеру\n  0) назад")
        ch = input_fn("> ").strip().lower()
        if ch == "0":
            return
        if ch == "a":
            t = input_fn("токен> ").strip()
            if t:
                xs.append(t)
        elif ch == "d":
            idx_s = input_fn("номер> ").strip()
            try:
                idx = int(idx_s)
                if 0 <= idx < len(xs):
                    xs.pop(idx)
            except ValueError:
                echo("Неверный номер.")


def edit_extra_env(
    values: dict[str, Any],
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    ev = values.setdefault("extra_env", {})
    if not isinstance(ev, dict):
        ev = {}
        values["extra_env"] = ev
    while True:
        echo("\n--- EXTRA_ENV ---")
        for k in sorted(ev.keys()):
            echo(f"  {k}={ev[k]!r}")
        echo("  a) добавить/изменить\n  d) удалить ключ\n  0) назад")
        ch = input_fn("> ").strip().lower()
        if ch == "0":
            return
        if ch == "a":
            k = input_fn("ключ> ").strip()
            if not k:
                continue
            v = input_fn("значение> ")
            ev[k] = v
        elif ch == "d":
            k = input_fn("ключ> ").strip()
            ev.pop(k, None)


def run_section_menu(
    document: dict[str, Any],
    schema: FrameworkSchemaDocument,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Цикл разделов до выхода. ``document`` — полный YAML профиля (с ``values`` и при необходимости ``runtime``)."""
    values = document.setdefault("values", {})
    if not isinstance(values, dict):
        values = {}
        document["values"] = values
    allow_runtime = document.get("type") != "imported_profile"
    while True:
        if allow_runtime:
            echo(
                "\nРазделы:\n  1) Базовые поля\n  2) Расширенные поля\n"
                "  3) Runtime (сервис)\n  4) extra_args\n  5) extra_env\n  0) Готово"
            )
        else:
            echo(
                "\nРазделы:\n  1) Базовые поля\n  2) Расширенные поля\n"
                "  4) extra_args\n  5) extra_env\n  0) Готово"
            )
        ch = input_fn("> ").strip()
        if ch == "0":
            return
        if ch == "1":
            edit_scalar_section(values, schema, "basic", input_fn=input_fn, echo=echo)
        elif ch == "2":
            edit_scalar_section(values, schema, "advanced", input_fn=input_fn, echo=echo)
        elif ch == "3" and allow_runtime:
            edit_runtime_section(document, input_fn=input_fn, echo=echo)
        elif ch == "4":
            edit_extra_args(values, input_fn=input_fn, echo=echo)
        elif ch == "5":
            edit_extra_env(values, input_fn=input_fn, echo=echo)
        else:
            echo("Неверный выбор.")


def run_save_dialog(
    *,
    framework: FrameworkName,
    root: Path,
    existing_profile_path: Path | None,
    profile_stem_default: str,
    input_fn: InputFn,
    echo: EchoFn,
    allow_overwrite: bool = True,
) -> SaveDialogResult:
    """
    FR-25: перезапись / новый профиль / новый preset / отмена.
    ``existing_profile_path`` — при редактировании; при создании ``None``.
    """
    echo("\nСохранить:")
    n = 1
    opt_map: dict[str, SaveAction] = {}
    if allow_overwrite and existing_profile_path is not None:
        echo(f"  {n}) Перезаписать текущий файл")
        opt_map[str(n)] = SaveAction.overwrite
        n += 1
    echo(f"  {n}) Новый профиль (другое имя файла)")
    opt_map[str(n)] = SaveAction.new_profile
    n += 1
    echo(f"  {n}) Сохранить как preset")
    opt_map[str(n)] = SaveAction.new_preset
    n += 1
    echo(f"  {n}) Отмена")
    opt_map[str(n)] = SaveAction.cancel
    ch = input_fn("> ").strip()
    act = opt_map.get(ch)
    if act is None or act == SaveAction.cancel:
        return SaveDialogResult(SaveAction.cancel)
    if act == SaveAction.overwrite:
        if existing_profile_path is None:
            return SaveDialogResult(SaveAction.cancel)
        return SaveDialogResult(SaveAction.overwrite, existing_profile_path)
    if act == SaveAction.new_profile:
        stem = input_fn(f"stem профиля [{profile_stem_default}]> ").strip() or profile_stem_default
        path = profiles_dir(framework, root) / f"{stem}.yaml"
        if path.exists():
            echo(f"Файл уже существует: {path}")
            return SaveDialogResult(SaveAction.cancel)
        return SaveDialogResult(SaveAction.new_profile, path)
    if act == SaveAction.new_preset:
        stem = input_fn("stem preset> ").strip()
        if not stem:
            return SaveDialogResult(SaveAction.cancel)
        path = presets_dir(framework, root) / f"{stem}.yaml"
        if path.exists():
            echo(f"Preset уже существует: {path}")
            return SaveDialogResult(SaveAction.cancel)
        return SaveDialogResult(SaveAction.new_preset, path)
    return SaveDialogResult(SaveAction.cancel)


def stem_exists_profile(framework: FrameworkName, stem: str, root: Path) -> bool:
    return (profiles_dir(framework, root) / f"{stem}.yaml").is_file()


def stem_exists_preset(framework: FrameworkName, stem: str, root: Path) -> bool:
    return (presets_dir(framework, root) / f"{stem}.yaml").is_file()
