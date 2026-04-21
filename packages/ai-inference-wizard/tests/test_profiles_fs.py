"""Файлы профилей."""

from __future__ import annotations

from pathlib import Path

from ai_inference_wizard.load import load_yaml_file
from ai_inference_wizard.profiles_fs import (
    list_profile_paths,
    load_validated_profile,
    save_profile,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_list_profile_paths(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    (root / "profiles" / "vllm").mkdir(parents=True)
    (root / "profiles" / "vllm" / "a.yaml").write_text("x: 1\n", encoding="utf-8")
    (root / "profiles" / "vllm" / "z.yaml").write_text("x: 1\n", encoding="utf-8")
    paths = list_profile_paths("vllm", root)
    assert [p.name for p in paths] == ["a.yaml", "z.yaml"]


def test_save_profile_roundtrip_validates(tmp_path: Path) -> None:
    root = tmp_path / "configs"
    (root / "profiles" / "vllm").mkdir(parents=True)
    src = load_yaml_file(FIXTURES / "profile-vllm.yaml")
    path = root / "profiles" / "vllm" / "copy.yaml"
    save_profile(path, src)
    _, vr = load_validated_profile(path)
    assert vr.ok
