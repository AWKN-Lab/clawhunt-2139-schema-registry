"""AC1：提交不符合 draft 2020-12 元模式的 schema 返回 400 且指明出错位置（接口测试）。"""

from __future__ import annotations

from conftest import ADMIN


def test_invalid_schema_returns_400_with_location(client, invalid_schema):
    status, body = client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1,
        "json_schema": invalid_schema, "changelog": "非法示例"})
    assert status == 400, body
    assert body["error"] == "invalid_schema"
    # 出错位置须指明：title 的 type 写了非法类型名
    assert body["location"] == "$.properties.title.type", body
    assert "draft 2020-12" in body["message"]


def test_invalid_type_value_returns_400_with_location(client):
    status, body = client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1,
        "json_schema": {"type": 123}, "changelog": "type 不是字符串"})
    assert status == 400, body
    assert body["error"] == "invalid_schema"
    assert body["location"] == "$.type", body


def test_valid_schema_returns_201(client, v1):
    status, body = client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1,
        "json_schema": v1, "changelog": "首版"})
    assert status == 201, body
    assert body["schema_id"] == "ops.event_plan"
    assert body["version"] == 1
    assert body["status"] == "draft"
    assert body["json_schema"]["required"] == ["title", "date", "venue"]


def test_invalid_schema_is_not_stored(client, invalid_schema):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1,
        "json_schema": invalid_schema})
    status, body = client.get("/api/gw/schemas?schema_id=ops.event_plan")
    assert status == 200
    assert body["versions"] == []


def test_non_admin_create_returns_403(client, v1):
    status, body = client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1},
        role="member")
    assert status == 403, body
    assert body["error"] == "forbidden"


def test_missing_role_create_returns_403(client, v1):
    status, body = client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1},
        role=None)
    assert status == 403, body
