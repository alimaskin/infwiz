"""Пути установки systemd и EnvironmentFile (см. proj/contracts/manifest-v1.yaml).

Запись в ``/etc`` и вызовы ``systemctl`` требуют повышения прав (sudo, helper, Ansible).
Режим «только сгенерировать» (render) не трогает системные каталоги — удобно для CI и Windows.
"""

from __future__ import annotations

import os
from pathlib import Path

# Переопределение каталогов (как AI_INFERENCE_WIZARD_CONFIG_ROOT для конфигов).
ENV_AI_ETC = "AI_INFERENCE_WIZARD_AI_ETC"
ENV_SYSTEMD_DIR = "AI_INFERENCE_WIZARD_SYSTEMD_DIR"

DEFAULT_AI_ETC = Path("/etc/ai-inference")
DEFAULT_SYSTEMD_DIR = Path("/etc/systemd/system")

# Пользователь сервиса по умолчанию (notes/file_structures.md, manifest).
DEFAULT_SERVICE_USER = "ai-runner"


def get_ai_etc_dir() -> Path:
    """Каталог ``*.env`` для ``EnvironmentFile=`` (по умолчанию ``/etc/ai-inference``)."""
    env = os.environ.get(ENV_AI_ETC)
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_AI_ETC


def get_systemd_dir() -> Path:
    """Каталог unit-файлов (по умолчанию ``/etc/systemd/system``)."""
    env = os.environ.get(ENV_SYSTEMD_DIR)
    if env:
        return Path(env).expanduser().resolve()
    return DEFAULT_SYSTEMD_DIR
