"""注册表单测：版本唯一、列表顺序、元模式校验、必填字段提取。"""

from __future__ import annotations

import pytest

from schema_registry.registry import (
    RegistryError,
    activate_version,
    create_version,
    get_version,
    list_versions,
    required_fields,
    resolve_active,
    validate_against_metaschema,
)


def test_duplicate_version_returns_409(conn, v1):
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    with pytest.raises(RegistryError) as excinfo:
        create_version(conn, "ops.event_plan", 1, v1, "重复", role="gateway_admin")
    assert excinfo.value.status == 409
    assert excinfo.value.code == "version_exists"


def test_version_must_be_positive_int(conn, v1):
    for bad in (0, -1, "1", 1.5, True):
        with pytest.raises(RegistryError) as excinfo:
            create_version(conn, "ops.event_plan", bad, v1, "", role="gateway_admin")
        assert excinfo.value.status == 400


def test_list_versions_ordered_by_version(conn, v1, v2):
    create_version(conn, "ops.event_plan", 2, v2, "v2", role="gateway_admin")
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    assert [r["version"] for r in list_versions(conn, "ops.event_plan")] == [1, 2]
    assert get_version(conn, "ops.event_plan", 2)["status"] == "draft"


def test_resolve_active_none_before_activation(conn, v1):
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    assert resolve_active(conn, "ops.event_plan") is None


def test_validate_metaschema_valid_and_invalid(v1, invalid_schema):
    assert validate_against_metaschema(v1) == []
    errors = validate_against_metaschema(invalid_schema)
    assert errors, "非法 schema 应有元模式错误"
    assert errors[0]["location"] == "$.properties.title.type"
    assert "nonsense-type" in errors[0]["message"]


def test_required_fields_helper(v1, v2):
    assert required_fields(v1) == ["title", "date", "venue"]
    assert required_fields(v2) == ["title", "date", "venue", "budget_cents"]
    assert required_fields({}) == []


def test_non_admin_create_raises_403(conn, v1):
    with pytest.raises(RegistryError) as excinfo:
        create_version(conn, "ops.event_plan", 1, v1, "", role="member")
    assert excinfo.value.status == 403


def test_activate_same_version_twice_is_idempotent(conn, v1):
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    first = activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    second = activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    assert first["status"] == "active"
    assert second["status"] == "active"
    assert second["added_required"] == []
    assert second["removed_required"] == []
