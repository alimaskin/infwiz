"""Точка входа CLI: меню и неинтерактивный preview / dry-run."""

from __future__ import annotations

import io
import locale
import os
import sys
from pathlib import Path
from typing import Any, Optional

import typer

from ai_inference_wizard.config import ENV_CONFIG_ROOT, FrameworkName, get_config_root, profiles_dir
from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.launch import LaunchSpec, build_launch_spec, format_preview_text
from ai_inference_wizard.cli_flows import (
    run_create_profile_flow,
    run_edit_profile_flow,
    run_import_command_flow,
    run_profile_actions_menu,
    run_templates_and_schema_menu,
)
from ai_inference_wizard.profiles_fs import (
    list_profile_paths,
    load_validated_profile_any,
    resolve_profile_path as resolve_profile_yaml_path,
)
from ai_inference_wizard.systemd_ctl import is_linux, write_text_atomic
from ai_inference_wizard.systemd_flows import (
    run_systemd_install_interactive,
    run_systemd_services_menu,
)
from ai_inference_wizard.systemd_install import SystemdInstallError, install_bundle, render_bundle
from ai_inference_wizard.systemd_render import normalize_unit_filename

app = typer.Typer(
    help="AI Inference Wizard — профили vLLM/SGLang: предпросмотр, dry-run, создание и редактирование профилей.",
    add_completion=False,
)

systemd_app = typer.Typer(
    help="Генерация unit systemd и EnvironmentFile в /etc (Linux; нужны права для install).",
    add_completion=False,
)
app.add_typer(systemd_app, name="systemd")

admin_app = typer.Typer(
    help="Администрирование схем полей (basic/advanced в frameworks/*.yaml).",
    add_completion=False,
)
app.add_typer(admin_app, name="admin")

_stdin_utf8_installed = False
_utf8_locale_applied = False


def _ensure_utf8_locale_for_process() -> None:
    """
    Если в процессе не UTF-8 ``LC_CTYPE`` (часто ``C``/``POSIX`` по SSH), ``input()`` и пути
    с не-ASCII ломаются. Переключаем локаль процесса на ``C.UTF-8`` без изменения глобальной
    конфигурации ОС (только этот процесс).
    """
    global _utf8_locale_applied
    if _utf8_locale_applied:
        return
    _utf8_locale_applied = True
    if sys.platform == "win32":
        return
    try:
        cur = locale.setlocale(locale.LC_CTYPE, None) or ""
    except Exception:
        cur = ""
    if "UTF" in cur.upper().replace("-", "_"):
        return
    os.environ["LC_ALL"] = "C.UTF-8"
    os.environ["LANG"] = "C.UTF-8"
    for name in ("C.UTF-8", "C.utf8", "en_US.UTF-8"):
        try:
            locale.setlocale(locale.LC_ALL, name)
            return
        except locale.Error:
            continue


def _ensure_utf8_stdin() -> None:
    """SSH и несовпадение локали дают невалидный UTF-8 в stdin — без этого ``input()`` падает."""
    global _stdin_utf8_installed
    if _stdin_utf8_installed:
        return
    _stdin_utf8_installed = True
    try:
        buf = getattr(sys.stdin, "buffer", None)
        if buf is None:
            return
        sys.stdin = io.TextIOWrapper(
            buf,
            encoding="utf-8",
            errors="replace",
            line_buffering=True,
        )
    except Exception:
        return


def _interactive_input(prompt: str = "") -> str:
    _ensure_utf8_locale_for_process()
    _ensure_utf8_stdin()
    return input(prompt)


def _resolve_profile_path(framework: FrameworkName, stem: str, root: Path) -> Path:
    try:
        return resolve_profile_yaml_path(framework, stem, root)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e


def _parse_framework(name: str) -> FrameworkName:
    n = name.strip().lower()
    if n == "vllm":
        return "vllm"
    if n == "sglang":
        return "sglang"
    raise typer.BadParameter("framework: vllm или sglang")


def run_preview_text(root: Path, framework: str, profile_stem: str) -> str:
    fw = _parse_framework(framework)
    path = _resolve_profile_path(fw, profile_stem, root)
    data, vr = load_validated_profile_any(path)
    if not vr.ok:
        msg = "; ".join(vr.errors)
        raise typer.BadParameter(f"валидация профиля: {msg}")
    schema = load_framework_schema(fw, root)
    spec = build_launch_spec(schema, data["values"])
    return format_preview_text(spec)


def load_launch_spec_and_document(
    root: Path, framework: str, profile_stem: str
) -> tuple[LaunchSpec, dict[str, Any]]:
    """Профиль (или imported_profile): ``LaunchSpec`` и сырой документ."""
    fw = _parse_framework(framework)
    path = _resolve_profile_path(fw, profile_stem, root)
    data, vr = load_validated_profile_any(path)
    if not vr.ok:
        msg = "; ".join(vr.errors)
        raise typer.BadParameter(f"валидация профиля: {msg}")
    schema = load_framework_schema(fw, root)
    spec = build_launch_spec(schema, data["values"])
    return spec, data


def _unit_name_from_document_or_arg(
    data: dict[str, Any], unit_name: Optional[str]
) -> str:
    if unit_name and unit_name.strip():
        return normalize_unit_filename(unit_name.strip())
    rt = data.get("runtime") or {}
    un = (rt.get("systemd_unit_name") or "").strip() if isinstance(rt, dict) else ""
    if not un:
        raise typer.BadParameter(
            "укажите --unit-name или поле runtime.systemd_unit_name в профиле"
        )
    return normalize_unit_filename(un)


def run_interactive_menu(root: Path) -> None:
    """Главное меню: предпросмотр, создание, редактирование."""
    while True:
        typer.echo("\nAI Inference Wizard\n===================\n")
        typer.echo(f"Корень конфигов: {root}\n")
        typer.echo(
            "Что сделать?\n"
            "  1) Работа с профилем (карточка, команда, проверки)\n"
            "  2) Создать профиль\n"
            "  3) Редактировать профиль\n"
            "  4) Импорт команды\n"
            "  5) Управление шаблонами и схемами\n"
            "  6) Установить systemd unit (Linux)\n"
            "  7) Состояние сервисов (Linux)\n"
            "  0) Выход"
        )
        choice = _interactive_input("> ").strip()
        if choice == "0":
            return
        if choice == "2":
            run_create_profile_flow(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice == "3":
            run_edit_profile_flow(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice == "4":
            run_import_command_flow(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice == "5":
            run_templates_and_schema_menu(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice == "6":
            run_systemd_install_interactive(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice == "7":
            run_systemd_services_menu(root, input_fn=_interactive_input, echo=typer.echo)
            continue
        if choice != "1":
            typer.echo("Неверный выбор.")
            continue

        typer.echo("Фреймворк:\n  1) vLLM\n  2) SGLang\n  0) Назад")
        fc = _interactive_input("> ").strip()
        if fc == "0":
            continue
        if fc == "1":
            fw: FrameworkName = "vllm"
        elif fc == "2":
            fw = "sglang"
        else:
            typer.echo("Неверный выбор.")
            continue

        paths = list_profile_paths(fw, root)
        if not paths:
            typer.echo(f"Нет профилей в {profiles_dir(fw, root)}")
            continue

        typer.echo(f"\nПрофили {fw}:")
        for i, p in enumerate(paths, start=1):
            typer.echo(f"  {i}) {p.stem}")
        typer.echo("  0) Назад")
        psel = _interactive_input("> ").strip()
        if psel == "0":
            continue
        try:
            idx = int(psel)
        except ValueError:
            typer.echo("Введите номер.")
            continue
        if idx < 1 or idx > len(paths):
            typer.echo("Неверный номер.")
            continue

        stem = paths[idx - 1].stem
        run_profile_actions_menu(root, fw, stem, input_fn=_interactive_input, echo=typer.echo)


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Каталог с подкаталогами frameworks/ и profiles/ (по умолчанию: ./configs от CWD).",
    ),
) -> None:
    """Без подкоманды запускается интерактивное меню."""
    root = get_config_root(config_root)
    ctx.obj = {"root": root}
    if ctx.invoked_subcommand is None:
        run_interactive_menu(root)
        raise typer.Exit(0)


def _get_root(ctx: typer.Context) -> Path:
    c: typer.Context | None = ctx
    while c is not None:
        obj = c.obj
        if isinstance(obj, dict) and "root" in obj:
            return obj["root"]
        c = c.parent
    return get_config_root(None)


@app.command("preview")
def preview_cmd(
    ctx: typer.Context,
    framework: str = typer.Argument(help="vllm или sglang"),
    profile: str = typer.Argument(help="имя файла профиля без .yaml"),
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Переопределить корень конфигов (иначе из callback или env).",
    ),
) -> None:
    """Печать предпросмотра команды и окружения (без запуска бинарника)."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    text = run_preview_text(root, framework, profile)
    typer.echo(text)


@app.command("dry-run")
def dry_run_cmd(
    ctx: typer.Context,
    framework: str = typer.Argument(help="vllm или sglang"),
    profile: str = typer.Argument(help="имя файла профиля без .yaml"),
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Переопределить корень конфигов.",
    ),
) -> None:
    """Синоним preview: только печать, subprocess не вызывается."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    text = run_preview_text(root, framework, profile)
    typer.echo(text)


@app.command("menu")
def menu_cmd(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Переопределить корень конфигов.",
    ),
) -> None:
    """Явно открыть интерактивное меню."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    run_interactive_menu(root)


@admin_app.command("schema")
def admin_schema_cmd(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
    framework: Optional[str] = typer.Option(
        None,
        "--framework",
        "-f",
        help="vllm или sglang (иначе спросит в интерактиве).",
    ),
) -> None:
    """Перенос полей между basic_fields и advanced_fields (резервная копия .bak)."""
    from ai_inference_wizard.admin_schema_flow import run_admin_schema_flow

    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    fw_sel: FrameworkName | None
    if framework:
        lf = framework.strip().lower()
        if lf == "vllm":
            fw_sel = "vllm"
        elif lf == "sglang":
            fw_sel = "sglang"
        else:
            raise typer.BadParameter("framework: vllm или sglang")
    else:
        fw_sel = None
    run_admin_schema_flow(root, input_fn=_interactive_input, echo=typer.echo, framework=fw_sel)


@app.command("create")
def create_cmd(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
) -> None:
    """Интерактивное создание профиля (с нуля / preset / копия)."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    run_create_profile_flow(root, input_fn=_interactive_input, echo=typer.echo)


@app.command("import-cmd")
def import_cmd(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
) -> None:
    """Интерактивный импорт вставленной команды в профиль imported_profile."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    run_import_command_flow(root, input_fn=_interactive_input, echo=typer.echo)


@app.command("edit")
def edit_cmd(
    ctx: typer.Context,
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
) -> None:
    """Интерактивное редактирование существующего профиля."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    run_edit_profile_flow(root, input_fn=_interactive_input, echo=typer.echo)


@systemd_app.command("render")
def systemd_render_cmd(
    _ctx: typer.Context,
    framework: str = typer.Argument(help="vllm или sglang"),
    profile: str = typer.Argument(help="stem файла профиля без .yaml"),
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
    output_dir: Optional[Path] = typer.Option(
        None,
        "--output-dir",
        help="Каталог для записи .env и .service (иначе печать в stdout).",
    ),
    unit_name: Optional[str] = typer.Option(
        None,
        "--unit-name",
        help="Имя unit; иначе runtime.systemd_unit_name в профиле.",
    ),
) -> None:
    """Сгенерировать текст unit и EnvironmentFile (без записи в /etc, если нет --output-dir)."""
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    spec, data = load_launch_spec_and_document(root, framework, profile)
    un = _unit_name_from_document_or_arg(data, unit_name)
    out = output_dir.expanduser().resolve() if output_dir is not None else None
    env_text, unit_text, paths = render_bundle(
        spec,
        un,
        ai_etc=out,
        systemd_dir=out,
    )
    if out is not None:
        write_text_atomic(paths.environment_file, env_text, mode=0o640)
        write_text_atomic(paths.unit_file, unit_text, mode=0o644)
        typer.echo(f"Записано:\n  {paths.environment_file}\n  {paths.unit_file}")
        return
    typer.echo("--- EnvironmentFile ---\n")
    typer.echo(env_text)
    typer.echo("--- Unit ---\n")
    typer.echo(unit_text)


@systemd_app.command("install")
def systemd_install_cmd(
    _ctx: typer.Context,
    framework: str = typer.Argument(help="vllm или sglang"),
    profile: str = typer.Argument(help="stem файла профиля без .yaml"),
    config_root: Optional[Path] = typer.Option(
        None,
        "--config-root",
        envvar=ENV_CONFIG_ROOT,
        help="Корень конфигов.",
    ),
    unit_name: Optional[str] = typer.Option(
        None,
        "--unit-name",
        help="Имя unit; иначе runtime.systemd_unit_name в профиле.",
    ),
    no_sudo: bool = typer.Option(
        False,
        "--no-sudo",
        help="Писать файлы от текущего пользователя (для тестов / каталог с правами записи).",
    ),
    sudo_n: bool = typer.Option(
        False,
        "--sudo-n",
        help="Неинтерактивный sudo (-n); падает, если нет cached credentials.",
    ),
    no_backup: bool = typer.Option(
        False,
        "--no-backup",
        help="Не создавать .bak перед перезаписью.",
    ),
    enable: bool = typer.Option(
        False,
        "--enable",
        help="systemctl enable после установки.",
    ),
    now: bool = typer.Option(
        False,
        "--now",
        help="Запустить сразу (enable --now или start).",
    ),
    skip_reload: bool = typer.Option(
        False,
        "--skip-daemon-reload",
        help="Не вызывать daemon-reload (редко нужно).",
    ),
) -> None:
    """Записать .env и .service в /etc и при необходимости enable/start (Linux, обычно нужен sudo)."""
    if not is_linux():
        typer.echo(
            "install предназначен для Linux с systemd. "
            "На другой ОС: ai-inference-wizard systemd render --output-dir …",
            err=True,
        )
        raise typer.Exit(1)
    root = get_config_root(config_root) if config_root is not None else _get_root(ctx)
    spec, data = load_launch_spec_and_document(root, framework, profile)
    un = _unit_name_from_document_or_arg(data, unit_name)
    try:
        paths_out = install_bundle(
            spec,
            un,
            backup=not no_backup,
            use_sudo=not no_sudo,
            sudo_n=sudo_n,
            daemon_reload=not skip_reload,
            enable=enable,
            now=now,
        )
    except SystemdInstallError as e:
        typer.echo(str(e), err=True)
        raise typer.Exit(1) from e
    typer.echo(f"Установлено:\n  {paths_out.environment_file}\n  {paths_out.unit_file}")
