"""Загрузка YAML без привязки к путям сервера."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def load_yaml_bytes(data: bytes) -> Any:
    return yaml.safe_load(data)


def load_yaml_string(text: str) -> Any:
    return yaml.safe_load(text)


def load_yaml_file(path: Path) -> Any:
    return yaml.safe_load(path.read_bytes())
