"""Сборка argv и env из framework schema и values профиля (фаза 2)."""

from __future__ import annotations

import shlex
from dataclasses import dataclass
from typing import Any

from ai_inference_wizard.models import FrameworkSchemaDocument


@dataclass(frozen=True)
class LaunchSpec:
    """Итог запуска: список аргументов без shell и полное окружение."""

    argv: list[str]
    env: dict[str, str]
    workdir: str | None = None
    run_as_user: str | None = None
    run_as_group: str | None = None


def _str_env_val(v: Any) -> str:
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


def _format_cli_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float):
        s = format(v, ".12g")
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return s or "0"
    return str(v)


def _merge_defaults(field_defs: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    """Подставляет defaults из field_defs для отсутствующих ключей (кроме bool — см. ниже)."""
    out = dict(raw)
    for name, spec in field_defs.items():
        if name in ("extra_env", "extra_args"):
            continue
        if name in out:
            continue
        if not isinstance(spec, dict):
            continue
        if spec.get("type") == "bool":
            continue
        if "default" in spec:
            out[name] = spec["default"]
    if "host_mode" not in out and "host_mode" in field_defs:
        hm = field_defs["host_mode"]
        if isinstance(hm, dict) and "default" in hm:
            out["host_mode"] = hm["default"]
    return out


def _resolve_host(field_defs: dict[str, Any], host_mode: str) -> str:
    hm = field_defs.get("host_mode") or {}
    values = hm.get("values") or {}
    entry = values.get(host_mode) or {}
    host = entry.get("host")
    if host is None:
        raise ValueError(f"неизвестный host_mode: {host_mode!r}")
    return str(host)


def _build_env(
    schema: FrameworkSchemaDocument,
    resolved: dict[str, Any],
    raw_values: dict[str, Any],
) -> dict[str, str]:
    """
    Порядок: default_env схемы → CUDA_VISIBLE_DEVICES (special_logic) → extra_env профиля.
    Значения приводятся к строкам.
    """
    env: dict[str, str] = {}
    base = schema.default_env or {}
    for k, v in base.items():
        env[k] = _str_env_val(v)

    sl = schema.special_logic or {}
    if sl.get("cuda_visible_devices_from_gpus") and "gpus" in resolved:
        gpus = resolved["gpus"]
        if isinstance(gpus, list):
            env["CUDA_VISIBLE_DEVICES"] = ",".join(str(x) for x in gpus)

    extra = raw_values.get("extra_env") or {}
    if isinstance(extra, dict):
        for k, v in extra.items():
            env[k] = _str_env_val(v)

    return env


def _vllm_argv(
    schema: FrameworkSchemaDocument,
    resolved: dict[str, Any],
    raw_values: dict[str, Any],
    env: dict[str, str],
) -> list[str]:
    ep = schema.entrypoint or {}
    cmd = str(ep.get("command", ""))
    sub = ep.get("subcommand")
    cm = schema.command_map or {}
    positional = list(cm.get("positional") or [])
    flags_map: dict[str, str] = dict(cm.get("flags") or {})
    bool_map: dict[str, str] = dict(cm.get("bool_flags") or {})
    sl = schema.special_logic or {}

    argv: list[str] = [cmd]
    if sub:
        argv.append(str(sub))

    for name in positional:
        if name not in resolved:
            raise ValueError(f"нет позиционного поля {name!r}")
        argv.append(_format_cli_value(resolved[name]))

    api_flag = sl.get("api_key_as_flag")

    for fname, flg in flags_map.items():
        if fname == "host":
            if "host" not in resolved:
                raise ValueError("нет поля host после резолва host_mode")
            argv.extend([flg, _format_cli_value(resolved["host"])])
            continue

        if fname == "port":
            if "port" not in resolved:
                continue
            pval = resolved["port"]
            argv.extend([flg, _format_cli_value(pval)])
            if api_flag and resolved.get("api_key") not in (None, ""):
                argv.extend([str(api_flag), str(resolved["api_key"])])
            continue

        if fname not in resolved:
            continue
        val = resolved[fname]
        if val is None:
            continue
        spec = (schema.field_defs or {}).get(fname) or {}
        if spec.get("optional") and val == spec.get("default"):
            continue
        argv.extend([flg, _format_cli_value(val)])

    for fname, flg in bool_map.items():
        if resolved.get(fname) is True:
            argv.append(flg)

    if sl.get("add_master_addr") is not None:
        argv.extend(["--master-addr", str(sl["add_master_addr"])])
    port_var = sl.get("add_master_port_from_env")
    if isinstance(port_var, str) and port_var in env:
        argv.extend(["--master-port", env[port_var]])

    extra_args = raw_values.get("extra_args") or []
    if isinstance(extra_args, list):
        for tok in extra_args:
            argv.append(str(tok))

    return argv


def _sglang_argv(
    schema: FrameworkSchemaDocument,
    resolved: dict[str, Any],
    raw_values: dict[str, Any],
) -> list[str]:
    ep = schema.entrypoint or {}
    py = str(ep.get("python", "python3"))
    module = str(ep.get("module", ""))
    cm = schema.command_map or {}
    flags_map: dict[str, str] = dict(cm.get("flags") or {})
    bool_map: dict[str, str] = dict(cm.get("bool_flags") or {})

    argv: list[str] = [py, "-m", module]

    for fname, flg in flags_map.items():
        if fname not in resolved:
            continue
        val = resolved[fname]
        if val is None:
            continue
        spec = (schema.field_defs or {}).get(fname) or {}
        if spec.get("optional") and val == spec.get("default"):
            continue
        argv.extend([flg, _format_cli_value(val)])

    for fname, flg in bool_map.items():
        if resolved.get(fname) is True:
            argv.append(flg)

    extra_args = raw_values.get("extra_args") or []
    if isinstance(extra_args, list):
        for tok in extra_args:
            argv.append(str(tok))

    return argv


def _resolve_common(
    schema: FrameworkSchemaDocument, raw_values: dict[str, Any]
) -> dict[str, Any]:
    fd = schema.field_defs or {}
    core = {k: v for k, v in raw_values.items() if k not in ("extra_env", "extra_args")}
    resolved = _merge_defaults(fd, core)
    if "host_mode" in resolved:
        resolved["host"] = _resolve_host(fd, str(resolved["host_mode"]))
    return resolved


def build_launch_spec(schema: FrameworkSchemaDocument, values: dict[str, Any]) -> LaunchSpec:
    """
    Строит LaunchSpec из валидированной схемы и values профиля / preset.

    Политика флагов: обычные поля выводятся, если значение не None и (для optional)
    отличается от default в field_defs; bool_flags — только при значении True.
    """
    raw = dict(values)
    resolved = _resolve_common(schema, raw)
    env = _build_env(schema, resolved, raw)
    defaults = schema.defaults or {}

    fw = (schema.framework or "").lower()
    if fw == "vllm":
        argv = _vllm_argv(schema, resolved, raw, env)
    elif fw == "sglang":
        argv = _sglang_argv(schema, resolved, raw)
    else:
        raise ValueError(f"неподдерживаемый framework: {schema.framework!r}")

    return LaunchSpec(
        argv=argv,
        env=env,
        workdir=defaults.get("workdir") if isinstance(defaults.get("workdir"), str) else None,
        run_as_user=defaults.get("run_as_user") if isinstance(defaults.get("run_as_user"), str) else None,
        run_as_group=defaults.get("run_as_group") if isinstance(defaults.get("run_as_group"), str) else None,
    )


def format_launch_normalized(spec: LaunchSpec) -> str:
    """Детерминированное представление для тестов: env по ключам, затем argv через shlex.join."""
    env_block = "\n".join(f"{k}={spec.env[k]}" for k in sorted(spec.env))
    argv_block = shlex.join(spec.argv)
    return f"{env_block}\n---\n{argv_block}"


def format_preview_text(spec: LaunchSpec) -> str:
    """Текст предпросмотра в духе notes/interactions.md (без маскирования секретов)."""
    lines = [
        "Итоговая команда",
        "================",
        "",
    ]
    if spec.run_as_user:
        lines.append(f"User: {spec.run_as_user}")
    if spec.workdir:
        lines.append(f"Workdir: {spec.workdir}")
    lines.append("")
    lines.append("Environment:")
    for k in sorted(spec.env.keys()):
        lines.append(f"  {k}={spec.env[k]}")
    lines.append("")
    lines.append("Command:")
    cmd = shlex.join(spec.argv)
    lines.append(f"  {cmd}")
    return "\n".join(lines)
