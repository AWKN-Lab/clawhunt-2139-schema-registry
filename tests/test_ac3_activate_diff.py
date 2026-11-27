"""AC3：激活响应列出相对上一版新增与删除的必填字段（接口测试）。"""

from __future__ import annotations

from schema_registry.registry import activate_version, create_version


def _v3_removed_fields(v2):
    v3 = dict(v2)
    v3["properties"] = {k: val for k, val in v2["properties"].items()
                        if k in ("title", "date")}
    v3["required"] = ["title", "date"]
    return v3


def test_activate_response_lists_added_required(client, v1, v2):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    client.post("/api/gw/schemas/ops.event_plan/versions/1/activate", {})
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 2, "json_schema": v2,
        "changelog": "新增必填字段 budget_cents"})
    status, body = client.post(
        "/api/gw/schemas/ops.event_plan/versions/2/activate", {})
    assert status == 200, body
    assert body["added_required"] == ["budget_cents"], body
    assert body["removed_required"] == [], body
    assert body["previous_version"] == 1
    assert body["retired_version"] == 1


def test_activate_response_lists_removed_required(conn, v1, v2):
    v3 = _v3_removed_fields(v2)
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    create_version(conn, "ops.event_plan", 2, v2, "v2", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 2, role="gateway_admin")
    create_version(conn, "ops.event_plan", 3, v3, "去掉 venue 与 budget_cents",
                   role="gateway_admin")
    result = activate_version(conn, "ops.event_plan", 3, role="gateway_admin")
    assert result["added_required"] == [], result
    assert result["removed_required"] == ["venue", "budget_cents"], result
    assert result["previous_version"] == 2


def test_first_activation_lists_all_required_as_added(client, v1):
    # 首版激活无上一版：上一版必填视为空集，全部必填字段均为新增。
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    status, body = client.post(
        "/api/gw/schemas/ops.event_plan/versions/1/activate", {})
    assert status == 200, body
    assert body["added_required"] == ["title", "date", "venue"], body
    assert body["removed_required"] == []
    assert body["previous_version"] is None
    assert body["retired_version"] is None


def test_activate_missing_version_returns_404(client):
    status, body = client.post(
        "/api/gw/schemas/ops.event_plan/versions/9/activate", {})
    assert status == 404, body
    assert body["error"] == "version_not_found"
