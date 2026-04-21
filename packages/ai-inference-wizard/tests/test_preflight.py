"""Preflight: порт, GPU, nvcc (фаза 7)."""

from __future__ import annotations

from unittest.mock import patch

from ai_inference_wizard.launch import LaunchSpec
from ai_inference_wizard.preflight import (
    check_nvcc,
    collect_preflight,
    effective_listen_port,
    format_preflight_text,
)


def test_effective_listen_port_from_values() -> None:
    spec = LaunchSpec(argv=[], env={})
    assert effective_listen_port({"port": 9000}, spec) == 9000


def test_effective_listen_port_from_env() -> None:
    spec = LaunchSpec(argv=[], env={"VLLM_PORT": "40111"})
    assert effective_listen_port({}, spec) == 40111


def test_check_nvcc_vllm_always_ok() -> None:
    ok, msg = check_nvcc("vllm")
    assert ok and msg is None


def test_collect_preflight_sglang_nvcc_missing(monkeypatch) -> None:
    monkeypatch.delenv("CUDA_HOME", raising=False)
    monkeypatch.setattr("ai_inference_wizard.preflight.shutil.which", lambda _x: None)

    spec = LaunchSpec(argv=[], env={})
    r = collect_preflight("sglang", {"port": 3000, "gpus": [0]}, spec)
    assert not r.nvcc_ok
    assert r.needs_confirmation()
    text = format_preflight_text(r)
    assert "nvcc" in text.lower()


def test_collect_preflight_port_busy(monkeypatch) -> None:
    spec = LaunchSpec(argv=[], env={})

    def fake_listen(port: int, host: str = "127.0.0.1") -> bool:
        return port == 9999

    monkeypatch.setattr(
        "ai_inference_wizard.preflight._tcp_port_has_listener",
        fake_listen,
    )
    r = collect_preflight("vllm", {"port": 9999, "gpus": [0]}, spec)
    assert r.port_in_use
    assert r.needs_confirmation()


@patch("ai_inference_wizard.preflight._query_gpu_uuid_to_index")
@patch("ai_inference_wizard.preflight._query_compute_apps")
def test_gpu_warnings_when_process_on_gpu(mock_apps, mock_uuid) -> None:
    mock_uuid.return_value = {"GPU-aaa": 0}
    mock_apps.return_value = [("GPU-aaa", "12345", "python")]
    spec = LaunchSpec(argv=[], env={})
    r = collect_preflight("vllm", {"port": 8000, "gpus": [0]}, spec)
    assert r.gpu_warnings
    assert "GPU 0" in r.gpu_warnings[0]
