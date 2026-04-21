"""Сборка документов профиля и preset; стартовые values по схеме."""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, Literal

from ai_inference_wizard.models import (
    FrameworkSchemaDocument,
    ImportedProfileDocument,
    PresetDocument,
    ProfileDocument,
)

SCHEMA_VERSION = 1


def _iso_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def new_meta(*, created_by: str | None = None, notes: str | None = None) -> dict[str, Any]:
    ts = _iso_now()
    m: dict[str, Any] = {"created_at": ts, "updated_at": ts}
    if created_by:
        m["created_by"] = created_by
    if notes:
        m["notes"] = notes
    return m


def new_import_meta(*, imported_by: str, notes: str | None = None) -> dict[str, Any]:
    m: dict[str, Any] = {
        "imported_by": imported_by,
        "imported_at": _iso_now(),
        "source": "pasted_command",
    }
    if notes:
        m["notes"] = notes
    return m


def initial_values_scratch(schema: FrameworkSchemaDocument) -> dict[str, Any]:
    """Значения по умолчанию из ``field_defs`` (включая bool), плюс ``extra_env``/``extra_args``."""
    fd = schema.field_defs or {}
    out: dict[str, Any] = {}
    for name, spec in fd.items():
        if name in ("extra_env", "extra_args"):
            continue
        if not isinstance(spec, dict):
            continue
        if "default" in spec:
            out[name] = copy.deepcopy(spec["default"])
    hm = fd.get("host_mode")
    if isinstance(hm, dict) and "default" in hm and "host_mode" not in out:
        out["host_mode"] = hm["default"]
    out.setdefault("extra_env", {})
    out.setdefault("extra_args", [])
    return out


def values_from_preset_document(preset: dict[str, Any]) -> dict[str, Any]:
    """Копия ``values`` из валидного preset-документа."""
    return copy.deepcopy(preset.get("values") or {})


def profile_document_new(
    *,
    name: str,
    framework: Literal["vllm", "sglang"],
    values: dict[str, Any],
    based_on: str | None = None,
    meta: dict[str, Any] | None = None,
    runtime: dict[str, Any] | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "type": "profile",
        "name": name,
        "framework": framework,
        "values": copy.deepcopy(values),
    }
    if based_on is not None:
        doc["based_on"] = based_on
    if meta is not None:
        doc["meta"] = copy.deepcopy(meta)
    if runtime is not None:
        doc["runtime"] = copy.deepcopy(runtime)
    ProfileDocument.model_validate(doc)
    return doc


def imported_profile_document_new(
    *,
    name: str,
    framework: Literal["vllm", "sglang"],
    source_command: str,
    values: dict[str, Any],
    parse_status: dict[str, Any] | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Новый документ ``imported_profile`` (импорт из вставленной команды)."""
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "type": "imported_profile",
        "name": name,
        "framework": framework,
        "source_command": source_command,
        "values": copy.deepcopy(values),
    }
    if parse_status is not None:
        doc["parse_status"] = copy.deepcopy(parse_status)
    if meta is not None:
        doc["meta"] = copy.deepcopy(meta)
    ImportedProfileDocument.model_validate(doc)
    return doc


def profile_document_from_copy(
    source: dict[str, Any],
    *,
    new_name: str,
    based_on_hint: str | None = None,
    meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Копия существующего профиля: новое имя, новые meta по умолчанию."""
    fw = source.get("framework")
    if fw not in ("vllm", "sglang"):
        raise ValueError("некорректный framework в источнике")
    src_name = source.get("name", "")
    bo = based_on_hint if based_on_hint is not None else str(src_name)
    values = copy.deepcopy(source.get("values") or {})
    rt = copy.deepcopy(source.get("runtime")) if source.get("runtime") else None
    return profile_document_new(
        name=new_name,
        framework=fw,
        values=values,
        based_on=bo,
        meta=meta or new_meta(),
        runtime=rt,
    )


def preset_document_new(
    *,
    name: str,
    framework: Literal["vllm", "sglang"],
    values: dict[str, Any],
    description: str | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "type": "preset",
        "name": name,
        "framework": framework,
        "values": copy.deepcopy(values),
    }
    if description:
        doc["description"] = description
    PresetDocument.model_validate(doc)
    return doc


def touch_meta_updated(doc: dict[str, Any]) -> None:
    """Обновляет ``meta.updated_at`` на месте."""
    meta = doc.setdefault("meta", {})
    meta["updated_at"] = _iso_now()
    if "created_at" not in meta:
        meta["created_at"] = meta["updated_at"]
