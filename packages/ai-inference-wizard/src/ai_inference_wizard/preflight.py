"""Проверки окружения перед запуском / systemd --now (фаза 7): порт, GPU, nvcc."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
from dataclasses import dataclass, field
from typing import Any

from ai_inference_wizard.config import FrameworkName
from ai_inference_wizard.launch import LaunchSpec


def effective_listen_port(values: dict[str, Any], spec: LaunchSpec) -> int | None:
    """Порт HTTP из ``values.port`` или из типичных env (VLLM_PORT и т.п.)."""
    p = values.get("port")
    if isinstance(p, int) and p > 0:
        return p
    if isinstance(p, str) and p.strip().isdigit():
        return int(p.strip(), 10)
    for key in ("VLLM_PORT", "SGLANG_PORT", "PORT"):
        v = spec.env.get(key)
        if v and str(v).strip().isdigit():
            return int(str(v).strip(), 10)
    return None


def _tcp_port_has_listener(port: int, host: str = "127.0.0.1") -> bool:
    """True, если к порту можно подключиться (что-то слушает)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.4)
    try:
        return s.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        s.close()


def _parse_ss_line_for_port(port: int) -> str | None:
    """Пытается получить строку о процессе с ``ss`` (Linux)."""
    try:
        r = subprocess.run(
            ["ss", "-lntp"],
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    needle = f":{port}"
    for line in r.stdout.splitlines():
        if needle in line and ("LISTEN" in line or "listen" in line.lower()):
            return line.strip()
    return None


@dataclass
class PreflightReport:
    """Результат проверок; не все поля заполняются на всех ОС."""

    framework: FrameworkName
    port: int | None = None
    port_in_use: bool = False
    port_detail: str | None = None
    gpu_warnings: list[str] = field(default_factory=list)
    nvcc_ok: bool = True
    nvcc_message: str | None = None
    nvidia_smi_unavailable: bool = False

    def needs_confirmation(self) -> bool:
        if self.port is not None and self.port_in_use:
            return True
        if self.gpu_warnings:
            return True
        if self.framework == "sglang" and not self.nvcc_ok:
            return True
        return False


def _query_gpu_uuid_to_index() -> dict[str, int]:
    """Маппинг GPU UUID → индекс из ``nvidia-smi``."""
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-gpu=index,uuid",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return {}
    if r.returncode != 0 or not r.stdout:
        return {}
    out: dict[str, int] = {}
    for line in r.stdout.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            idx = int(parts[0], 10)
        except ValueError:
            continue
        uuid = parts[1].strip()
        if uuid:
            out[uuid] = idx
    return out


def _query_compute_apps() -> list[tuple[str, str, str]]:
    """Список (gpu_uuid, pid, process_name)."""
    try:
        r = subprocess.run(
            [
                "nvidia-smi",
                "--query-compute-apps=gpu_uuid,pid,process_name",
                "--format=csv,noheader,nounits",
            ],
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return []
    if r.returncode != 0 or not r.stdout.strip():
        return []
    rows: list[tuple[str, str, str]] = []
    for line in r.stdout.strip().splitlines():
        parts = [x.strip() for x in line.split(",")]
        if len(parts) < 3:
            continue
        rows.append((parts[0], parts[1], parts[2]))
    return rows


def _check_gpus(selected: list[int], uuid_to_idx: dict[str, int], apps: list[tuple[str, str, str]]) -> list[str]:
    warnings: list[str] = []
    sel_set = set(selected)
    for gpu_uuid, pid, pname in apps:
        idx = uuid_to_idx.get(gpu_uuid.strip())
        if idx is None:
            continue
        if idx in sel_set:
            warnings.append(f"GPU {idx}: процесс PID {pid} ({pname})")
    return warnings


def check_nvcc(framework: FrameworkName) -> tuple[bool, str | None]:
    """Для SGLang — наличие nvcc (JIT). Для vLLM — всегда ok."""
    if framework != "sglang":
        return True, None
    cuda_home = os.environ.get("CUDA_HOME", "").strip()
    candidates: list[str] = []
    w = shutil.which("nvcc")
    if w:
        candidates.append(w)
    if cuda_home:
        candidates.append(os.path.join(cuda_home, "bin", "nvcc"))
    for c in candidates:
        if c and os.path.isfile(c):
            return True, None
    return False, (
        "Не найден nvcc (CUDA toolkit). SGLang может не запуститься при JIT-сборке "
        "(FlashInfer и т.п.). Укажите CUDA_HOME или установите toolkit."
    )


def collect_preflight(
    framework: FrameworkName,
    values: dict[str, Any],
    spec: LaunchSpec,
) -> PreflightReport:
    """Собирает предупреждения без интерактива (для тестов и CLI)."""
    report = PreflightReport(framework=framework)
    port = effective_listen_port(values, spec)
    report.port = port

    if port is not None and port > 0:
        busy = _tcp_port_has_listener(port)
        report.port_in_use = busy
        if busy:
            detail = _parse_ss_line_for_port(port)
            if detail:
                report.port_detail = detail
            else:
                report.port_detail = f"порт {port} занят (есть слушатель на 127.0.0.1)"

    gpus = values.get("gpus")
    selected: list[int] = []
    if isinstance(gpus, list):
        for x in gpus:
            try:
                selected.append(int(x))
            except (TypeError, ValueError):
                pass

    uuid_to_idx = _query_gpu_uuid_to_index()
    if not uuid_to_idx and selected:
        try:
            subprocess.run(
                ["nvidia-smi", "--version"],
                capture_output=True,
                timeout=5,
            )
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            report.nvidia_smi_unavailable = True
            report.gpu_warnings.append(
                "nvidia-smi недоступен — проверка занятости GPU пропущена."
            )
    elif selected:
        apps = _query_compute_apps()
        report.gpu_warnings.extend(_check_gpus(selected, uuid_to_idx, apps))

    ok, msg = check_nvcc(framework)
    report.nvcc_ok = ok
    report.nvcc_message = msg

    return report


def format_preflight_text(report: PreflightReport) -> str:
    """Человекочитаемое резюме для вывода в CLI."""
    lines: list[str] = []
    if report.port is not None and report.port_in_use:
        lines.append(f"Порт {report.port} занят.")
        if report.port_detail:
            lines.append(f"  {report.port_detail}")
    for w in report.gpu_warnings:
        lines.append(w)
    if report.framework == "sglang" and not report.nvcc_ok and report.nvcc_message:
        lines.append(report.nvcc_message)
    if not lines:
        return "Проверки: замечаний нет."
    return "\n".join(lines)


def confirm_continue(input_fn: Any, echo: Any, prompt: str = "Продолжить? [y/N]: ") -> bool:
    line = input_fn(prompt).strip().lower()
    return line in ("y", "yes", "д", "да")
