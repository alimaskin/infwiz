"""Обёртки ``systemctl`` и ``journalctl`` (фаза 6)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def is_linux() -> bool:
    return sys.platform.startswith("linux")


class SystemdCommandError(RuntimeError):
    """Ошибка выполнения ``systemctl`` / ``journalctl`` (права, не найдено)."""


def _sudo_prefix(use_sudo: bool, sudo_n: bool) -> list[str]:
    if not use_sudo:
        return []
    return ["sudo"] + (["-n"] if sudo_n else [])


def run_systemctl(
    args: list[str],
    *,
    use_sudo: bool = False,
    sudo_n: bool = False,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """
    Запуск ``systemctl`` с опциональным ``sudo``.

    При ``check=True`` и ненулевом коде выбрасывает :class:`SystemdCommandError`.
    """
    cmd = _sudo_prefix(use_sudo, sudo_n) + ["systemctl"] + args
    try:
        r = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError as e:
        raise SystemdCommandError(
            "systemctl не найден (нужен Linux с systemd в PATH)"
        ) from e
    if check and r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip()
        raise SystemdCommandError(
            f"systemctl {' '.join(args)}: {err or r.returncode}"
        )
    return r


def run_journalctl(
    unit: str,
    *,
    lines: int = 50,
    use_sudo: bool = False,
    sudo_n: bool = False,
) -> str:
    """Последние ``lines`` строк журнала для unit (``-u``)."""
    u = unit.strip()
    if not u.endswith(".service"):
        u = f"{u}.service"
    cmd = _sudo_prefix(use_sudo, sudo_n) + [
        "journalctl",
        "-u",
        u,
        "-n",
        str(lines),
        "--no-pager",
    ]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError as e:
        raise SystemdCommandError("journalctl не найден") from e
    if r.returncode != 0:
        err = (r.stderr or r.stdout or "").strip()
        raise SystemdCommandError(
            f"journalctl: {err or r.returncode}"
        )
    return r.stdout or ""


def unit_is_active(
    unit: str,
    *,
    use_sudo: bool = False,
    sudo_n: bool = False,
) -> bool:
    u = unit.strip()
    if not u.endswith(".service"):
        u = f"{u}.service"
    r = run_systemctl(
        ["is-active", "--quiet", u],
        use_sudo=use_sudo,
        sudo_n=sudo_n,
        check=False,
    )
    return r.returncode == 0


def unit_is_enabled(
    unit: str,
    *,
    use_sudo: bool = False,
    sudo_n: bool = False,
) -> bool:
    u = unit.strip()
    if not u.endswith(".service"):
        u = f"{u}.service"
    r = run_systemctl(
        ["is-enabled", "--quiet", u],
        use_sudo=use_sudo,
        sudo_n=sudo_n,
        check=False,
    )
    return r.returncode == 0


def write_text_atomic(path: Path, content: str, *, mode: int | None = None) -> None:
    """Запись UTF-8 без sudo (режим render в каталог пользователя)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)
    if mode is not None:
        try:
            path.chmod(mode)
        except (NotImplementedError, OSError):
            pass
