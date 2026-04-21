"""Корень дерева конфигов (frameworks/, profiles/)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

FrameworkName = Literal["vllm", "sglang"]

ENV_CONFIG_ROOT = "AI_INFERENCE_WIZARD_CONFIG_ROOT"


def get_config_root(explicit: Path | None = None) -> Path:
    """
    Базовый каталог с подкаталогами ``frameworks/``, ``profiles/``, ``presets/``.

    Приоритет: аргумент ``explicit`` → переменная окружения
    :envvar:`AI_INFERENCE_WIZARD_CONFIG_ROOT` → ``./configs`` относительно текущего каталога процесса.
    """
    if explicit is not None:
        return explicit.expanduser().resolve()
    env = os.environ.get(ENV_CONFIG_ROOT)
    if env:
        return Path(env).expanduser().resolve()
    return (Path.cwd() / "configs").resolve()


def frameworks_dir(root: Path | None = None) -> Path:
    r = root if root is not None else get_config_root()
    return r / "frameworks"


def framework_schema_path(framework: FrameworkName, root: Path | None = None) -> Path:
    return frameworks_dir(root) / f"{framework}.yaml"


def profiles_dir(framework: FrameworkName, root: Path | None = None) -> Path:
    r = root if root is not None else get_config_root()
    return r / "profiles" / framework


def presets_dir(framework: FrameworkName, root: Path | None = None) -> Path:
    """Каталог ``presets/<framework>/``."""
    r = root if root is not None else get_config_root()
    return r / "presets" / framework
