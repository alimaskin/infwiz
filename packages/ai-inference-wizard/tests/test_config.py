"""Корень конфигов."""

from __future__ import annotations

from pathlib import Path

import pytest

from ai_inference_wizard.config import ENV_CONFIG_ROOT, get_config_root
from ai_inference_wizard.deployment_paths import (
    ENV_AI_ETC,
    ENV_SYSTEMD_DIR,
    get_ai_etc_dir,
    get_systemd_dir,
)


def test_config_root_explicit(tmp_path: Path) -> None:
    r = get_config_root(tmp_path / "cfg")
    assert r == (tmp_path / "cfg").resolve()


def test_config_root_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_CONFIG_ROOT, str(tmp_path / "from_env"))
    r = get_config_root(None)
    assert r == (tmp_path / "from_env").resolve()


def test_deployment_paths_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv(ENV_AI_ETC, str(tmp_path / "etc_ai"))
    monkeypatch.setenv(ENV_SYSTEMD_DIR, str(tmp_path / "systemd"))
    assert get_ai_etc_dir() == (tmp_path / "etc_ai").resolve()
    assert get_systemd_dir() == (tmp_path / "systemd").resolve()
