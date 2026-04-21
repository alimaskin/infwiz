"""Интерактивные сценарии systemd: установка unit и экран «Состояние сервисов» (фаза 6)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from ai_inference_wizard.config import FrameworkName, profiles_dir
from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.launch import build_launch_spec
from ai_inference_wizard.profiles_fs import (
    list_profile_paths,
    load_validated_profile_any,
    resolve_profile_path,
)
from ai_inference_wizard.systemd_ctl import (
    SystemdCommandError,
    is_linux,
    run_journalctl,
    run_systemctl,
    unit_is_active,
    unit_is_enabled,
)
from ai_inference_wizard.preflight import collect_preflight, confirm_continue, format_preflight_text
from ai_inference_wizard.systemd_install import SystemdInstallError, install_bundle
from ai_inference_wizard.systemd_render import normalize_unit_filename

InputFn = Callable[[str], str]
EchoFn = Callable[[str], None]


def list_profile_systemd_units(root: Path) -> list[tuple[FrameworkName, str, str]]:
    """Профили с непустым ``runtime.systemd_unit_name``: (framework, stem, unit_name)."""
    out: list[tuple[FrameworkName, str, str]] = []
    for fw in ("vllm", "sglang"):
        for p in list_profile_paths(fw, root):
            data, vr = load_validated_profile_any(p)
            if not vr.ok:
                continue
            rt = data.get("runtime") or {}
            un = rt.get("systemd_unit_name") or ""
            if isinstance(un, str) and un.strip():
                out.append((fw, p.stem, un.strip()))
    return out


def _pick_framework(input_fn: InputFn, echo: EchoFn) -> FrameworkName | None:
    echo("Фреймворк:\n  1) vLLM\n  2) SGLang\n  0) Отмена")
    ch = input_fn("> ").strip()
    if ch == "1":
        return "vllm"
    if ch == "2":
        return "sglang"
    return None


def run_systemd_install_interactive(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
    use_sudo: bool = True,
    sudo_n: bool = False,
    preselect: tuple[FrameworkName, str] | None = None,
) -> None:
    """Выбор профиля → имя unit → enable/start → установка."""
    if not is_linux():
        echo(
            "Генерация unit рассчитана на Linux с systemd. "
            "На другой ОС используйте: ai-inference-wizard systemd render --output-dir …",
            err=True,
        )
        return

    path: Path
    fw: FrameworkName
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
            echo(f"Нет профилей в {profiles_dir(fw, root)}")
            return

        echo(f"\nПрофили {fw}:")
        for i, p in enumerate(paths, start=1):
            echo(f"  {i}) {p.stem}")
        echo("  0) Отмена")
        psel = input_fn("> ").strip()
        if psel == "0":
            return
        try:
            idx = int(psel)
        except ValueError:
            echo("Введите номер.")
            return
        if idx < 1 or idx > len(paths):
            echo("Неверный номер.")
            return

        path = paths[idx - 1]
    data, vr = load_validated_profile_any(path)
    if not vr.ok:
        echo("; ".join(vr.errors), err=True)
        return

    schema = load_framework_schema(fw, root)
    spec = build_launch_spec(schema, data["values"])

    rt = data.get("runtime") or {}
    default_un = (rt.get("systemd_unit_name") or "").strip() if isinstance(rt, dict) else ""
    prompt = f"Имя systemd unit [{default_un or 'my-vllm.service'}]: "
    line = input_fn(prompt).strip()
    unit_name = line or default_un or "my-vllm.service"
    try:
        unit_name = normalize_unit_filename(unit_name)
    except ValueError as e:
        echo(str(e), err=True)
        return

    en = input_fn("Включить автозапуск после перезагрузки? [Y/n]: ").strip().lower()
    enable = en in ("", "y", "yes", "д", "да")
    st = input_fn("Запустить сейчас (start)? [Y/n]: ").strip().lower()
    now = st in ("", "y", "yes", "д", "да")

    report = collect_preflight(fw, data["values"], spec)
    if report.needs_confirmation():
        echo("\n--- Проверка окружения ---\n")
        echo(format_preflight_text(report))
        if now:
            if not confirm_continue(
                input_fn,
                echo,
                "Продолжить установку unit и запуск (start) при этих замечаниях? [y/N]: ",
            ):
                echo("Отмена.")
                return
        else:
            if not confirm_continue(
                input_fn,
                echo,
                "Продолжить только установку файлов (без start)? [y/N]: ",
            ):
                echo("Отмена.")
                return

    echo("\n--- Предпросмотр: будет записано в /etc (нужны права) ---\n")
    try:
        paths_out = install_bundle(
            spec,
            unit_name,
            backup=True,
            use_sudo=use_sudo,
            sudo_n=sudo_n,
            daemon_reload=True,
            enable=enable,
            now=now,
        )
        echo(f"Готово:\n  {paths_out.environment_file}\n  {paths_out.unit_file}")
    except SystemdInstallError as e:
        echo(str(e), err=True)


def _status_label(unit: str, *, use_sudo: bool, sudo_n: bool) -> str:
    try:
        active = unit_is_active(unit, use_sudo=use_sudo, sudo_n=sudo_n)
        en = unit_is_enabled(unit, use_sudo=use_sudo, sudo_n=sudo_n)
    except (SystemdCommandError, OSError):
        return "unknown"
    a = "active" if active else "inactive"
    e = "enabled" if en else "disabled"
    return f"{a}, {e}"


def run_systemd_services_menu(
    root: Path,
    *,
    input_fn: InputFn,
    echo: EchoFn,
    use_sudo: bool = True,
    sudo_n: bool = False,
) -> None:
    """Список unit из профилей → статус / логи / start / stop / restart."""
    if not is_linux():
        echo(
            "Управление сервисами доступно на Linux с systemd.",
            err=True,
        )
        return

    units = list_profile_systemd_units(root)
    if not units:
        echo(
            "Нет профилей с заполненным runtime.systemd_unit_name. "
            "Укажите имя unit в редакторе профиля (раздел «Сервис») или установите unit через меню."
        )
        return

    while True:
        echo("\nСостояние сервисов\n==================\n")
        for i, (_fw, stem, un) in enumerate(units, start=1):
            st = _status_label(un, use_sudo=use_sudo, sudo_n=sudo_n)
            echo(f"  {i}) {un}  ({stem})  {st}")
        echo("  0) Назад")
        sel = input_fn("> ").strip()
        if sel == "0":
            return
        try:
            idx = int(sel)
        except ValueError:
            echo("Введите номер.")
            continue
        if idx < 1 or idx > len(units):
            echo("Неверный номер.")
            continue

        _fw, _stem, un = units[idx - 1]
        while True:
            echo(
                f"\n{un}\n"
                "  1) Показать статус (systemctl status)\n"
                "  2) Показать логи (journalctl)\n"
                "  3) Перезапустить\n"
                "  4) Остановить\n"
                "  5) Запустить\n"
                "  0) Назад"
            )
            act = input_fn("> ").strip()
            if act == "0":
                break
            try:
                if act == "1":
                    r = run_systemctl(
                        ["status", "--no-pager", un],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=False,
                    )
                    echo((r.stdout or r.stderr or "").rstrip() or "(пусто)")
                elif act == "2":
                    text = run_journalctl(
                        un,
                        lines=80,
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                    )
                    echo(text.rstrip() or "(пусто)")
                elif act == "3":
                    run_systemctl(
                        ["restart", un],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=True,
                    )
                    echo("Перезапуск выполнен.")
                elif act == "4":
                    run_systemctl(
                        ["stop", un],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=True,
                    )
                    echo("Остановлено.")
                elif act == "5":
                    run_systemctl(
                        ["start", un],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=True,
                    )
                    echo("Запущено.")
                else:
                    echo("Неверный выбор.")
            except SystemdCommandError as e:
                echo(str(e), err=True)
