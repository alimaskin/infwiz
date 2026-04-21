"""Запись unit/env в ``/etc`` с бэкапом и вызов ``systemctl`` (фаза 6)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from ai_inference_wizard.deployment_paths import get_ai_etc_dir, get_systemd_dir
from ai_inference_wizard.launch import LaunchSpec
from ai_inference_wizard.systemd_ctl import SystemdCommandError, run_systemctl
from ai_inference_wizard.systemd_render import (
    SystemdBundlePaths,
    default_paths_for_unit,
    normalize_unit_filename,
    render_environment_file,
    render_service_unit,
)


class SystemdInstallError(RuntimeError):
    """Ошибка установки или ``systemctl`` (права, отсутствие sudo, не-Linux)."""


def _backup_if_exists(path: Path) -> None:
    if path.is_file():
        bak = path.with_name(path.name + ".bak")
        shutil.copy2(path, bak)


def _write_with_sudo(
    dest: Path,
    content: str,
    *,
    mode_oct: str,
    use_sudo: bool,
    sudo_n: bool,
) -> None:
    """Запись файла; при ``use_sudo`` — ``sudo install`` из временного файла."""
    data = content.encode("utf-8")
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not use_sudo:
        dest.write_bytes(data)
        dest.chmod(int(mode_oct, 8))
        return

    sudo_cmd = ["sudo"]
    if sudo_n:
        sudo_cmd.append("-n")
    with tempfile.NamedTemporaryFile(delete=False) as tmp:
        tmp.write(data)
        tmp_path = tmp.name
    try:
        cmd = sudo_cmd + [
            "install",
            "-m",
            mode_oct,
            "-o",
            "root",
            "-g",
            "root",
            tmp_path,
            str(dest),
        ]
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip()
            raise SystemdInstallError(
                f"не удалось записать {dest}: {err or r.returncode}"
            )
    except FileNotFoundError as e:
        raise SystemdInstallError(
            "команда sudo или install недоступна; используйте --output-dir / режим без sudo"
        ) from e
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def render_bundle(
    spec: LaunchSpec,
    unit_filename: str,
    *,
    ai_etc: Path | None = None,
    systemd_dir: Path | None = None,
    description: str | None = None,
) -> tuple[str, str, SystemdBundlePaths]:
    """
    Возвращает (текст ``.env``, текст ``.service``, пути назначения).

    ``environment_file_path`` в unit — абсолютный путь.
    """
    ai = ai_etc if ai_etc is not None else get_ai_etc_dir()
    sd = systemd_dir if systemd_dir is not None else get_systemd_dir()
    paths = default_paths_for_unit(unit_filename, ai_etc=ai, systemd_dir=sd)
    env_abs = str(paths.environment_file.resolve())
    env_text = render_environment_file(spec)
    unit_text = render_service_unit(
        spec,
        unit_filename=unit_filename,
        environment_file_path=env_abs,
        description=description,
    )
    return env_text, unit_text, paths


def install_bundle(
    spec: LaunchSpec,
    unit_filename: str,
    *,
    ai_etc: Path | None = None,
    systemd_dir: Path | None = None,
    description: str | None = None,
    backup: bool = True,
    use_sudo: bool = True,
    sudo_n: bool = False,
    daemon_reload: bool = True,
    enable: bool = False,
    now: bool = False,
) -> SystemdBundlePaths:
    """
    Записывает ``.env`` и ``.service``, опционально ``daemon-reload`` и ``enable``/``start``.

    Порядок: env → unit → ``daemon-reload`` → ``enable`` / ``start``.
    """
    env_text, unit_text, paths = render_bundle(
        spec,
        unit_filename,
        ai_etc=ai_etc,
        systemd_dir=systemd_dir,
        description=description,
    )
    u = normalize_unit_filename(unit_filename)

    try:
        if backup:
            _backup_if_exists(paths.environment_file)
            _backup_if_exists(paths.unit_file)

        _write_with_sudo(
            paths.environment_file,
            env_text,
            mode_oct="640",
            use_sudo=use_sudo,
            sudo_n=sudo_n,
        )
        _write_with_sudo(
            paths.unit_file,
            unit_text,
            mode_oct="644",
            use_sudo=use_sudo,
            sudo_n=sudo_n,
        )

        if daemon_reload:
            try:
                run_systemctl(
                    ["daemon-reload"],
                    use_sudo=use_sudo,
                    sudo_n=sudo_n,
                    check=True,
                )
            except SystemdCommandError as e:
                raise SystemdInstallError(str(e)) from e

        if enable and now:
            try:
                run_systemctl(
                    ["enable", "--now", u],
                    use_sudo=use_sudo,
                    sudo_n=sudo_n,
                    check=True,
                )
            except SystemdCommandError as e:
                raise SystemdInstallError(str(e)) from e
        else:
            if enable:
                try:
                    run_systemctl(
                        ["enable", u],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=True,
                    )
                except SystemdCommandError as e:
                    raise SystemdInstallError(str(e)) from e
            if now:
                try:
                    run_systemctl(
                        ["start", u],
                        use_sudo=use_sudo,
                        sudo_n=sudo_n,
                        check=True,
                    )
                except SystemdCommandError as e:
                    raise SystemdInstallError(str(e)) from e
    except SystemdInstallError:
        raise
    except Exception as e:
        raise SystemdInstallError(str(e)) from e

    return paths
