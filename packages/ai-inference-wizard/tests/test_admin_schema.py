"""Админ-схема: перенос полей (фаза 7)."""

from __future__ import annotations

from ai_inference_wizard.admin_schema_flow import move_field


def test_move_field_to_basic() -> None:
    data = {
        "field_defs": {"a": {"type": "string"}, "b": {"type": "int"}},
        "basic_fields": ["a"],
        "advanced_fields": ["b"],
    }
    move_field(data, "b", to_basic=True)
    assert data["basic_fields"] == ["a", "b"]
    assert data["advanced_fields"] == []


def test_move_field_to_advanced() -> None:
    data = {
        "field_defs": {"a": {"type": "string"}, "b": {"type": "int"}},
        "basic_fields": ["a", "b"],
        "advanced_fields": [],
    }
    move_field(data, "a", to_basic=False)
    assert data["basic_fields"] == ["b"]
    assert data["advanced_fields"] == ["a"]
