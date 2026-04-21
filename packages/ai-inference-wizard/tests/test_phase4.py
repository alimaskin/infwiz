"""Фаза 4: фабрика профилей, presets_fs, поля, сохранение."""

from __future__ import annotations

import shutil
from pathlib import Path

from typer.testing import CliRunner

from ai_inference_wizard.cli import app
from ai_inference_wizard.config import presets_dir
from ai_inference_wizard.field_values import format_value_for_display, parse_field_input
from ai_inference_wizard.frameworks_fs import load_framework_schema
from ai_inference_wizard.interactive_edit import SaveAction, run_save_dialog
from ai_inference_wizard.launch import build_launch_spec
from ai_inference_wizard.presets_fs import list_preset_paths, load_validated_preset, save_preset
from ai_inference_wizard.profile_factory import (
    initial_values_scratch,
    preset_document_new,
    profile_document_new,
    values_from_preset_document,
)
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _tree_with_fw(tmp: Path) -> Path:
    root = tmp / "configs"
    (root / "frameworks").mkdir(parents=True)
    shutil.copy(FIXTURES / "vllm.framework.yaml", root / "frameworks" / "vllm.yaml")
    return root


def test_initial_values_scratch_has_extra(tmp_path: Path) -> None:
    root = _tree_with_fw(tmp_path)
    schema = load_framework_schema("vllm", root)
    v = initial_values_scratch(schema)
    assert "extra_env" in v and "extra_args" in v
    assert isinstance(v["extra_args"], list)


def test_preset_to_profile_and_launch(tmp_path: Path) -> None:
    root = _tree_with_fw(tmp_path)
    (root / "presets" / "vllm").mkdir(parents=True)
    shutil.copy(FIXTURES / "preset-vllm.yaml", root / "presets" / "vllm" / "qwen.yaml")
    paths = list_preset_paths("vllm", root)
    assert len(paths) == 1
    pdata, vr = load_validated_preset(paths[0])
    assert vr.ok
    vals = values_from_preset_document(pdata)
    doc = profile_document_new(
        name="from-preset",
        framework="vllm",
        values=vals,
        based_on=pdata["name"],
    )
    schema = load_framework_schema("vllm", root)
    build_launch_spec(schema, doc["values"])


def test_save_preset_roundtrip(tmp_path: Path) -> None:
    root = _tree_with_fw(tmp_path)
    (root / "presets" / "vllm").mkdir(parents=True)
    pdoc = preset_document_new(
        name="t",
        framework="vllm",
        values={"model": "x", "gpus": [0], "extra_env": {}, "extra_args": []},
        description="d",
    )
    path = presets_dir("vllm", root) / "t.yaml"
    save_preset(path, pdoc)
    data, vr = load_validated_preset(path)
    assert vr.ok
    assert data["type"] == "preset"


def test_parse_host_mode() -> None:
    fd = {
        "type": "enum",
        "values": {"localhost": {"host": "127.0.0.1"}, "lan_and_tailscale": {"host": "0.0.0.0"}},
    }
    assert parse_field_input("host_mode", fd, "localhost") == "localhost"


def test_save_dialog_cancel() -> None:
    root = Path("/tmp")
    r = run_save_dialog(
        framework="vllm",
        root=root,
        existing_profile_path=None,
        profile_stem_default="x",
        input_fn=lambda _: "3",  # cancel при трёх пунктах без overwrite
        echo=lambda _: None,
        allow_overwrite=False,
    )
    assert r.action == SaveAction.cancel


def test_cli_create_help() -> None:
    runner = CliRunner()
    out = runner.invoke(app, ["create", "--help"])
    assert out.exit_code == 0
    assert "create" in out.stdout.lower() or "профил" in out.stdout.lower()


def test_cli_edit_help() -> None:
    runner = CliRunner()
    out = runner.invoke(app, ["edit", "--help"])
    assert out.exit_code == 0


def test_format_display() -> None:
    assert "0" in format_value_for_display([0, 1])
