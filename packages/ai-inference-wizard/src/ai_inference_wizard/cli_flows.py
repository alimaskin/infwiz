"""Интерактивные сценарии создания и редактирования профиля (фаза 4)."""

from __future__ import annotations

import getpass
from pathlib import Path
from typing import Callable, Literal

from ai_inference_wizard.config import FrameworkName, profiles_dir
from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.interactive_edit import (
    SaveAction,
    run_save_dialog,
    run_section_menu,
)
from ai_inference_wizard.launch import build_launch_spec, format_preview_text
from ai_inference_wizard.command_import import parse_pasted_command, parse_pasted_command_auto
from ai_inference_wizard.models import ImportedProfileDocument, ProfileDocument
from ai_inference_wizard.presets_fs import list_preset_paths, load_validated_preset, save_preset
from ai_inference_wizard.profile_factory import (
    imported_profile_document_new,
    initial_values_scratch,
    new_import_meta,
    new_meta,
    preset_document_new,
    profile_document_from_copy,
    profile_document_new,
    touch_meta_updated,
    values_from_preset_document,
)
from ai_inference_wizard.profiles_fs import (
    list_profile_paths,
    load_validated_profile_any,
    resolve_profile_path,
    save_profile,
)

InputFn = Callable[[str], str]
EchoFn = Callable[[str], None]


def _preview_text(root: Path, fw: FrameworkName, document: dict) -> str:
    schema = load_framework_schema(fw, root)
    spec = build_launch_spec(schema, document["values"])
    return format_preview_text(spec)


def _validate_profile_document(doc: dict) -> None:
    if doc.get("type") == "imported_profile":
        ImportedProfileDocument.model_validate(doc)
    else:
        ProfileDocument.model_validate(doc)


def _read_multiline_command(input_fn: InputFn, echo: EchoFn) -> str:
    echo("Вставьте команду; завершите пустой строкой (дважды Enter если одна строка):")
    lines: list[str] = []
    while True:
        line = input_fn("")
        if line == "":
            break
        lines.append(line)
    return "\n".join(lines)


def run_import_command_flow(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Импорт вставленной команды в ``imported_profile`` YAML."""
    echo("Фреймворк:\n  1) vLLM\n  2) SGLang\n  3) Автоопределение\n  0) Отмена")
    ch = input_fn("> ").strip()
    if ch == "0":
        return
    if ch == "1":
        fw_choice: FrameworkName | Literal["auto"] = "vllm"
    elif ch == "2":
        fw_choice = "sglang"
    elif ch == "3":
        fw_choice = "auto"
    else:
        echo("Неверный выбор.")
        return

    text = _read_multiline_command(input_fn, echo)
    if not text.strip():
        echo("Пустой ввод.")
        return

    schema_vllm = load_framework_schema("vllm", root)
    schema_sglang = load_framework_schema("sglang", root)
    schemas = {"vllm": schema_vllm, "sglang": schema_sglang}

    fw: FrameworkName
    if fw_choice == "auto":
        parsed = parse_pasted_command_auto(text, schemas)
        if parsed.detected_framework is None:
            echo("Укажите фреймворк вручную:\n  1) vLLM\n  2) SGLang\n  0) Отмена")
            ch2 = input_fn("> ").strip()
            if ch2 == "0":
                return
            if ch2 == "1":
                fw = "vllm"
            elif ch2 == "2":
                fw = "sglang"
            else:
                echo("Неверный выбор.")
                return
            parsed = parse_pasted_command(text, schemas[fw], fw)
        else:
            fw = parsed.detected_framework
    else:
        fw = fw_choice
        parsed = parse_pasted_command(text, schemas[fw], fw)

    echo("\n--- Результат импорта ---")
    v = parsed.values
    echo(f"model: {v.get('model')!r}")
    echo(f"gpus: {v.get('gpus')!r}")
    echo(f"port: {v.get('port')!r}")
    ws = parsed.parse_status.get("warnings") or []
    if ws:
        echo("Предупреждения:")
        for w in ws:
            echo(f"  - {w}")
    xa = v.get("extra_args") or []
    if xa:
        echo(f"extra_args ({len(xa)} токенов): {xa!r}")

    stem = input_fn("Имя нового профиля (stem файла)> ").strip()
    if not stem:
        echo("Отмена.")
        return
    if (profiles_dir(fw, root) / f"{stem}.yaml").exists():
        echo("Файл с таким именем уже есть.")
        return

    doc = imported_profile_document_new(
        name=stem,
        framework=fw,
        source_command=text.strip(),
        values=parsed.values,
        parse_status=parsed.parse_status,
        meta=new_import_meta(imported_by=getpass.getuser()),
    )

    if input_fn("Редактировать разделы? (y/N)> ").strip().lower() in ("y", "yes", "д", "да"):
        run_section_menu(doc, schemas[fw], input_fn=input_fn, echo=echo)

    echo("\n--- Предпросмотр ---\n")
    try:
        echo(_preview_text(root, fw, doc))
    except Exception as e:
        echo(f"Предпросмотр не удался: {e}", err=True)

    sr = run_save_dialog(
        framework=fw,
        root=root,
        existing_profile_path=None,
        profile_stem_default=doc["name"],
        input_fn=input_fn,
        echo=echo,
        allow_overwrite=False,
    )
    if sr.action == SaveAction.cancel:
        echo("Отмена сохранения.")
        return
    try:
        ImportedProfileDocument.model_validate(doc)
    except Exception as e:
        echo(f"Документ не проходит валидацию: {e}", err=True)
        return

    if sr.action == SaveAction.new_profile and sr.target_path:
        doc["name"] = sr.target_path.stem
        save_profile(sr.target_path, doc)
        echo(f"Сохранено: {sr.target_path}")
    elif sr.action == SaveAction.new_preset and sr.target_path:
        pdoc = preset_document_new(
            name=sr.target_path.stem,
            framework=fw,
            values=doc["values"],
            description=None,
        )
        save_preset(sr.target_path, pdoc)
        echo(f"Сохранено preset: {sr.target_path}")
    else:
        echo("Сохранение не выполнено.")


def _pick_framework(input_fn: InputFn, echo: EchoFn) -> FrameworkName | None:
    echo("Фреймворк:\n  1) vLLM\n  2) SGLang\n  0) Отмена")
    ch = input_fn("> ").strip()
    if ch == "1":
        return "vllm"
    if ch == "2":
        return "sglang"
    return None


def run_create_profile_flow(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    fw = _pick_framework(input_fn, echo)
    if fw is None:
        return
    echo(
        "\nРежим:\n  1) С нуля\n  2) Из preset\n  3) Копия профиля\n"
        "  4) Из готовой команды (импорт)\n  0) Отмена"
    )
    mode = input_fn("> ").strip()
    if mode == "0":
        return
    if mode == "4":
        run_import_command_flow(root, input_fn=input_fn, echo=echo)
        return
    schema = load_framework_schema(fw, root)

    if mode == "1":
        values = initial_values_scratch(schema)
        stem = input_fn("Имя нового профиля (stem файла)> ").strip()
        if not stem:
            echo("Отмена.")
            return
        if (profiles_dir(fw, root) / f"{stem}.yaml").exists():
            echo("Файл с таким именем уже есть.")
            return
        doc = profile_document_new(
            name=stem,
            framework=fw,
            values=values,
            meta=new_meta(created_by=getpass.getuser()),
        )
    elif mode == "2":
        paths = list_preset_paths(fw, root)
        if not paths:
            echo("Нет preset-файлов.")
            return
        for i, p in enumerate(paths, start=1):
            echo(f"  {i}) {p.stem}")
        idx_s = input_fn("Номер preset> ").strip()
        try:
            p = paths[int(idx_s) - 1]
        except (ValueError, IndexError):
            echo("Неверный номер.")
            return
        pdata, vr = load_validated_preset(p)
        if not vr.ok:
            echo("; ".join(vr.errors), err=True)
            return
        values = values_from_preset_document(pdata)
        stem = input_fn("Имя нового профиля (stem)> ").strip()
        if not stem:
            echo("Отмена.")
            return
        if (profiles_dir(fw, root) / f"{stem}.yaml").exists():
            echo("Файл уже существует.")
            return
        doc = profile_document_new(
            name=stem,
            framework=fw,
            values=values,
            based_on=pdata.get("name"),
            meta=new_meta(created_by=getpass.getuser()),
        )
    elif mode == "3":
        paths = list_profile_paths(fw, root)
        if not paths:
            echo("Нет профилей.")
            return
        for i, p in enumerate(paths, start=1):
            echo(f"  {i}) {p.stem}")
        idx_s = input_fn("Номер профиля-источника> ").strip()
        try:
            p = paths[int(idx_s) - 1]
        except (ValueError, IndexError):
            echo("Неверный номер.")
            return
        src, vr = load_validated_profile_any(p)
        if not vr.ok:
            echo("; ".join(vr.errors), err=True)
            return
        stem = input_fn("Имя нового профиля (stem)> ").strip()
        if not stem:
            echo("Отмена.")
            return
        if (profiles_dir(fw, root) / f"{stem}.yaml").exists():
            echo("Файл уже существует.")
            return
        doc = profile_document_from_copy(src, new_name=stem)
    else:
        echo("Неверный режим.")
        return

    run_section_menu(doc, schema, input_fn=input_fn, echo=echo)

    echo("\n--- Предпросмотр ---\n")
    try:
        echo(_preview_text(root, fw, doc))
    except Exception as e:
        echo(f"Предпросмотр не удался: {e}", err=True)

    sr = run_save_dialog(
        framework=fw,
        root=root,
        existing_profile_path=None,
        profile_stem_default=doc["name"],
        input_fn=input_fn,
        echo=echo,
        allow_overwrite=False,
    )
    if sr.action == SaveAction.cancel:
        echo("Отмена сохранения.")
        return
    try:
        _validate_profile_document(doc)
    except Exception as e:
        echo(f"Профиль не проходит валидацию: {e}", err=True)
        return

    if sr.action == SaveAction.new_profile and sr.target_path:
        doc["name"] = sr.target_path.stem
        save_profile(sr.target_path, doc)
        echo(f"Сохранено: {sr.target_path}")
    elif sr.action == SaveAction.new_preset and sr.target_path:
        pdoc = preset_document_new(
            name=sr.target_path.stem,
            framework=fw,
            values=doc["values"],
            description=None,
        )
        save_preset(sr.target_path, pdoc)
        echo(f"Сохранено preset: {sr.target_path}")
    else:
        echo("Сохранение не выполнено.")


def run_edit_profile_flow(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
    preselect: tuple[FrameworkName, str] | None = None,
) -> None:
    path: Path
    if preselect is not None:
        fw, stem = preselect
        try:
            path = resolve_profile_path(fw, stem, root)
        except ValueError as e:
            echo(str(e), err=True)
            return
    else:
        fw = _pick_framework(input_fn, echo)
        if fw is None:
            return
        paths = list_profile_paths(fw, root)
        if not paths:
            echo("Нет профилей.")
            return
        for i, p in enumerate(paths, start=1):
            echo(f"  {i}) {p.stem}")
        echo("  0) Отмена")
        idx_s = input_fn("> ").strip()
        if idx_s == "0":
            return
        try:
            path = paths[int(idx_s) - 1]
        except (ValueError, IndexError):
            echo("Неверный номер.")
            return
    data, vr = load_validated_profile_any(path)
    if not vr.ok:
        echo("; ".join(vr.errors), err=True)
        return
    schema = load_framework_schema(fw, root)
    run_section_menu(data, schema, input_fn=input_fn, echo=echo)

    echo("\n--- Предпросмотр ---\n")
    try:
        echo(_preview_text(root, fw, data))
    except Exception as e:
        echo(f"Предпросмотр: {e}", err=True)

    touch_meta_updated(data)
    sr = run_save_dialog(
        framework=fw,
        root=root,
        existing_profile_path=path,
        profile_stem_default=path.stem,
        input_fn=input_fn,
        echo=echo,
    )
    if sr.action == SaveAction.cancel:
        echo("Отмена сохранения.")
        return
    try:
        _validate_profile_document(data)
    except Exception as e:
        echo(f"Валидация: {e}", err=True)
        return

    if sr.action == SaveAction.overwrite and sr.target_path:
        save_profile(sr.target_path, data)
        echo(f"Обновлено: {sr.target_path}")
    elif sr.action == SaveAction.new_profile and sr.target_path:
        data["name"] = sr.target_path.stem
        save_profile(sr.target_path, data)
        echo(f"Сохранено: {sr.target_path}")
    elif sr.action == SaveAction.new_preset and sr.target_path:
        pdoc = preset_document_new(
            name=sr.target_path.stem,
            framework=fw,
            values=data["values"],
        )
        save_preset(sr.target_path, pdoc)
        echo(f"Сохранено preset: {sr.target_path}")


def run_profile_actions_menu(
    root: Path,
    fw: FrameworkName,
    stem: str,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Карточка профиля и действия (фаза 7)."""
    from ai_inference_wizard.profile_card import format_profile_card
    from ai_inference_wizard.preflight import collect_preflight, format_preflight_text
    from ai_inference_wizard.systemd_flows import run_systemd_install_interactive

    try:
        resolve_profile_path(fw, stem, root)
    except ValueError as e:
        echo(str(e), err=True)
        return

    while True:
        path = resolve_profile_path(fw, stem, root)
        data, vr = load_validated_profile_any(path)
        if not vr.ok:
            echo("; ".join(vr.errors), err=True)
            return
        schema = load_framework_schema(fw, root)
        try:
            spec = build_launch_spec(schema, data["values"])
        except Exception as e:
            echo(f"Сборка команды: {e}", err=True)
            return

        echo("")
        echo(format_profile_card(schema, data, spec))
        echo(
            "\nДействия:\n"
            "  1) Показать итоговую команду (предпросмотр)\n"
            "  2) Проверить окружение (порт / GPU / nvcc)\n"
            "  3) Изменить профиль\n"
            "  4) Установить systemd unit (Linux)\n"
            "  0) Назад"
        )
        act = input_fn("> ").strip()
        if act == "0":
            return
        if act == "1":
            echo("\n" + format_preview_text(spec) + "\n")
        elif act == "2":
            report = collect_preflight(fw, data["values"], spec)
            echo("\n" + format_preflight_text(report) + "\n")
        elif act == "3":
            run_edit_profile_flow(root, input_fn=input_fn, echo=echo, preselect=(fw, stem))
        elif act == "4":
            run_systemd_install_interactive(
                root, input_fn=input_fn, echo=echo, preselect=(fw, stem)
            )
        else:
            echo("Неверный выбор.")


def run_templates_and_schema_menu(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
) -> None:
    """Preset-ы и (при AI_INFERENCE_WIZARD_ADMIN=1) управление схемой."""
    import os

    fw = _pick_framework(input_fn, echo)
    if fw is None:
        return
    paths = list_preset_paths(fw, root)
    echo(f"\nPreset-ы ({fw}) в {root / 'presets' / fw}:")
    if not paths:
        echo("  (нет файлов *.yaml)")
    else:
        for i, p in enumerate(paths, start=1):
            echo(f"  {i}) {p.stem}")
    echo(
        "\nРедактируйте YAML preset вручную или создавайте профиль из preset "
        "через «Создать профиль»."
    )

    if os.environ.get("AI_INFERENCE_WIZARD_ADMIN", "").strip() in ("1", "true", "yes", "y"):
        if input_fn("Открыть управление схемой (basic/advanced)? [y/N]> ").strip().lower() in (
            "y",
            "yes",
            "д",
            "да",
        ):
            from ai_inference_wizard.admin_schema_flow import run_admin_schema_flow

            run_admin_schema_flow(root, input_fn=input_fn, echo=echo, framework=fw)
