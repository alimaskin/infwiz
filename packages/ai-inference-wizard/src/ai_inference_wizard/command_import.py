"""Разбор вставленной строки запуска в values + parse_status (фаза 5)."""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Any, Literal

from ai_inference_wizard.models import FrameworkSchemaDocument

FrameworkLiteral = Literal["vllm", "sglang"]


@dataclass
class ParsedImport:
    """Результат разбора вставленной команды."""

    values: dict[str, Any]
    parse_status: dict[str, Any]
    detected_framework: FrameworkLiteral | None = None
    warnings: list[str] = field(default_factory=list)


_VAR_ASSIGN_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")


def _is_env_assignment(token: str) -> bool:
    return bool(_VAR_ASSIGN_RE.match(token))


def split_env_and_argv(text: str) -> tuple[dict[str, str], list[str]]:
    """POSIX shlex по нормализованной строке; ведущие VAR=value → env, остальное → argv."""
    normalized = " ".join(text.strip().split())
    if not normalized:
        return {}, []
    try:
        parts = shlex.split(normalized, posix=True)
    except ValueError:
        parts = normalized.split()

    env: dict[str, str] = {}
    i = 0
    while i < len(parts) and _is_env_assignment(parts[i]):
        key, _, val = parts[i].partition("=")
        env[key] = val
        i += 1
    return env, parts[i:]


def detect_framework_from_argv(argv: list[str]) -> FrameworkLiteral | None:
    """Эвристики по argv (после shlex)."""
    if not argv:
        return None
    joined_lower = " ".join(argv).lower()
    if "vllm" in joined_lower and "serve" in joined_lower:
        return "vllm"
    if "sglang.launch_server" in joined_lower:
        return "sglang"
    if "-m" in argv:
        mi = argv.index("-m")
        if mi + 1 < len(argv) and "sglang" in argv[mi + 1].lower():
            return "sglang"
    return None


def _host_to_host_mode(fd: dict[str, Any], host: str) -> tuple[str, bool]:
    hm = fd.get("host_mode") or {}
    values = hm.get("values") or {}
    if not isinstance(values, dict):
        return "localhost", True
    for mode_name, entry in values.items():
        if not isinstance(entry, dict):
            continue
        if str(entry.get("host")) == host:
            return str(mode_name), False
    return "localhost", True


def _coerce_field(fname: str, raw: str, spec: dict[str, Any]) -> Any:
    t = spec.get("type")
    if t == "int":
        return int(raw)
    if t == "float":
        return float(raw)
    if t == "bool":
        return raw.lower() in ("1", "true", "yes", "on")
    if t == "gpu_list":
        return [int(x.strip()) for x in raw.split(",") if x.strip() != ""]
    return raw


def _invert_flag_maps(schema: FrameworkSchemaDocument) -> tuple[dict[str, str], dict[str, str]]:
    cm = schema.command_map or {}
    flags = dict(cm.get("flags") or {})
    bools = dict(cm.get("bool_flags") or {})
    inv_flag: dict[str, str] = {}
    for fname, flg in flags.items():
        inv_flag[str(flg)] = fname
    inv_bool: dict[str, str] = {}
    for fname, flg in bools.items():
        inv_bool[str(flg)] = fname
    return inv_flag, inv_bool


def _parse_cuda_gpus(env: dict[str, str]) -> list[int] | None:
    raw = env.get("CUDA_VISIBLE_DEVICES")
    if raw is None or raw.strip() == "":
        return None
    out: list[int] = []
    for part in raw.split(","):
        p = part.strip()
        if p == "":
            continue
        out.append(int(p))
    return out


def _parse_vllm(argv: list[str], env: dict[str, str], schema: FrameworkSchemaDocument) -> ParsedImport:
    fd = schema.field_defs or {}
    sl = schema.special_logic or {}
    warnings: list[str] = []

    values: dict[str, Any] = {"extra_env": {}, "extra_args": []}
    extra_args: list[str] = values["extra_args"]
    extra_env: dict[str, str] = values["extra_env"]

    inv_flag, inv_bool = _invert_flag_maps(schema)
    api_key_flag = sl.get("api_key_as_flag")
    if isinstance(api_key_flag, str):
        inv_flag[api_key_flag] = "__api_key__"

    add_master = sl.get("add_master_addr")
    master_port_env = sl.get("add_master_port_from_env")

    try:
        si = argv.index("serve")
    except ValueError:
        si = -1

    if si >= 0:
        if si + 1 < len(argv) and not str(argv[si + 1]).startswith("-"):
            values["model"] = str(argv[si + 1])
            i = si + 2
        else:
            i = si + 1
    else:
        i = 0
        warnings.append("Не найдена подкоманда serve для vLLM")

    while i < len(argv):
        tok = str(argv[i])
        if not tok.startswith("-"):
            i += 1
            continue

        if tok in inv_bool:
            fn = inv_bool[tok]
            spec = fd.get(fn) or {}
            if spec.get("type") == "bool":
                values[fn] = True
            i += 1
            continue

        if tok in inv_flag:
            fn = inv_flag[tok]
            if fn == "__api_key__":
                if i + 1 < len(argv):
                    values["api_key"] = str(argv[i + 1])
                    i += 2
                else:
                    warnings.append("Флаг --api-key без значения")
                    i += 1
                continue
            if i + 1 >= len(argv):
                warnings.append(f"Флаг {tok} без значения")
                i += 1
                continue
            nxt = str(argv[i + 1])
            if fn == "host":
                mode, unk = _host_to_host_mode(fd, nxt)
                values["host_mode"] = mode
                if unk:
                    warnings.append(f"Неизвестный --host {nxt!r}, принят host_mode={mode!r}")
            else:
                spec = fd.get(fn) or {}
                try:
                    values[fn] = _coerce_field(fn, nxt, spec)
                except (ValueError, TypeError):
                    warnings.append(f"Не удалось привести {fn} из {nxt!r}")
                    extra_args.extend([tok, nxt])
            i += 2
            continue

        # master-* как raw при наличии special_logic генерации
        if tok == "--master-addr":
            if i + 1 < len(argv):
                extra_args.extend([tok, str(argv[i + 1])])
                if add_master is not None:
                    warnings.append("Аргумент --master-addr распознан как raw flag")
                i += 2
            else:
                extra_args.append(tok)
                i += 1
            continue
        if tok == "--master-port":
            if i + 1 < len(argv):
                extra_args.extend([tok, str(argv[i + 1])])
                if master_port_env:
                    warnings.append("Аргумент --master-port распознан как raw flag")
                i += 2
            else:
                extra_args.append(tok)
                i += 1
            continue

        if i + 1 < len(argv) and not str(argv[i + 1]).startswith("-"):
            extra_args.extend([tok, str(argv[i + 1])])
            i += 2
        else:
            extra_args.append(tok)
            i += 1

    gpus = _parse_cuda_gpus(env)
    if gpus is not None:
        values["gpus"] = gpus

    for k, v in env.items():
        if k == "CUDA_VISIBLE_DEVICES":
            continue
        extra_env[k] = v

    success = "full" if not warnings and not extra_args else "partial"
    if extra_args:
        success = "partial"
    parse_status: dict[str, Any] = {"success": success, "warnings": warnings}
    return ParsedImport(values=values, parse_status=parse_status, detected_framework="vllm", warnings=warnings)


def _parse_sglang(argv: list[str], env: dict[str, str], schema: FrameworkSchemaDocument) -> ParsedImport:
    fd = schema.field_defs or {}
    warnings: list[str] = []
    values: dict[str, Any] = {"extra_env": {}, "extra_args": []}
    extra_args: list[str] = values["extra_args"]
    extra_env: dict[str, str] = values["extra_env"]

    inv_flag, inv_bool = _invert_flag_maps(schema)

    # argv: ... -m sglang.launch_server [--flags...]
    start = 0
    if "-m" in argv:
        start = argv.index("-m") + 2
    i = start
    while i < len(argv):
        tok = str(argv[i])
        if not tok.startswith("-"):
            i += 1
            continue
        if tok in inv_bool:
            fn = inv_bool[tok]
            spec = fd.get(fn) or {}
            if spec.get("type") == "bool":
                values[fn] = True
            i += 1
            continue
        if tok in inv_flag:
            fn = inv_flag[tok]
            if i + 1 >= len(argv):
                warnings.append(f"Флаг {tok} без значения")
                i += 1
                continue
            nxt = str(argv[i + 1])
            if fn == "host":
                mode, unk = _host_to_host_mode(fd, nxt)
                values["host_mode"] = mode
                if unk:
                    warnings.append(f"Неизвестный --host {nxt!r}, принят host_mode={mode!r}")
            else:
                spec = fd.get(fn) or {}
                try:
                    values[fn] = _coerce_field(fn, nxt, spec)
                except (ValueError, TypeError):
                    warnings.append(f"Не удалось привести {fn} из {nxt!r}")
                    extra_args.extend([tok, nxt])
            i += 2
            continue
        if i + 1 < len(argv) and not str(argv[i + 1]).startswith("-"):
            extra_args.extend([tok, str(argv[i + 1])])
            i += 2
        else:
            extra_args.append(tok)
            i += 1

    gpus = _parse_cuda_gpus(env)
    if gpus is not None:
        values["gpus"] = gpus

    for k, v in env.items():
        if k == "CUDA_VISIBLE_DEVICES":
            continue
        extra_env[k] = v

    success = "full" if not warnings and not extra_args else "partial"
    if extra_args:
        success = "partial"
    parse_status = {"success": success, "warnings": warnings}
    return ParsedImport(values=values, parse_status=parse_status, detected_framework="sglang", warnings=warnings)


def parse_pasted_command(
    text: str,
    schema: FrameworkSchemaDocument,
    framework: FrameworkLiteral,
) -> ParsedImport:
    """Разбор вставленного текста для указанного фреймворка и загруженной схемы."""
    env, argv = split_env_and_argv(text)
    if framework == "vllm":
        return _parse_vllm(argv, env, schema)
    return _parse_sglang(argv, env, schema)


def parse_pasted_command_auto(
    text: str,
    schema_by_fw: dict[FrameworkLiteral, FrameworkSchemaDocument],
) -> ParsedImport:
    """
    Автоопределение фреймворка по argv; при неуверенности — ``detected_framework is None``
    и пустой частичный результат.
    """
    env, argv = split_env_and_argv(text)
    fw = detect_framework_from_argv(argv)
    if fw is None:
        return ParsedImport(
            values={"extra_env": dict(env), "extra_args": []},
            parse_status={
                "success": "partial",
                "warnings": ["Не удалось определить фреймворк (vLLM или SGLang)"],
            },
            detected_framework=None,
            warnings=["Не удалось определить фреймворк (vLLM или SGLang)"],
        )
    schema = schema_by_fw[fw]
    parsed = parse_pasted_command(text, schema, fw)
    parsed.detected_framework = fw
    return parsed
