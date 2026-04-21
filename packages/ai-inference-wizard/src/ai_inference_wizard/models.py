"""Pydantic-модели артефактов; «сырые» values остаются dict до фазы сборки CLI."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class ArtifactKind(str, Enum):
    framework_schema = "framework_schema"
    preset = "preset"
    profile = "profile"
    imported_profile = "imported_profile"


class PresetDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int
    type: Literal["preset"]
    name: str
    framework: Literal["vllm", "sglang"]
    values: dict[str, Any]
    description: str | None = None


class ProfileDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int
    type: Literal["profile"]
    name: str
    framework: Literal["vllm", "sglang"]
    values: dict[str, Any]
    based_on: str | None = None
    meta: dict[str, Any] | None = None
    runtime: dict[str, Any] | None = None


class ImportedProfileDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int
    type: Literal["imported_profile"]
    name: str
    framework: Literal["vllm", "sglang"]
    source_command: str
    values: dict[str, Any]
    parse_status: dict[str, Any] | None = None
    meta: dict[str, Any] | None = None


class FrameworkSchemaDocument(BaseModel):
    """Схема фреймворка: дополнительные ключи из будущих версий допускаются."""

    model_config = ConfigDict(extra="allow")

    schema_version: int
    framework: str
    display_name: str = Field(..., description="Человекочитаемое имя")
    entrypoint: dict[str, Any]
    field_defs: dict[str, Any]
    command_map: dict[str, Any]
    defaults: dict[str, Any] | None = None
    default_env: dict[str, Any] | None = None
    basic_fields: list[str] | None = None
    advanced_fields: list[str] | None = None
    special_logic: dict[str, Any] | None = None
