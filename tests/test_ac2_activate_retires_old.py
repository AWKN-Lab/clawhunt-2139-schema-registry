"""AC2：启用新版本后旧版本状态变为 retired，同一 schema_id 只有 1 个 active（数据库断言）。"""

from __future__ import annotations

from schema_registry.registry import (
    activate_version,
    create_version,
    list_versions,
    resolve_active,
)


def test_activate_retires_old_version_in_db(conn, v1, v2):
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    create_version(conn, "ops.event_plan", 2, v2, "新增必填字段 budget_cents",
                   role="gateway_admin")
    result = activate_version(conn, "ops.event_plan", 2, role="gateway_admin")
    assert result["retired_version"] == 1

    # 数据库断言：旧版 retired、新版 active、active 有且仅有 1 个。
    rows = {r["version"]: r["status"] for r in list_versions(conn, "ops.event_plan")}
    assert rows == {1: "retired", 2: "active"}, rows
    active_count = conn.execute(
        "SELECT COUNT(*) FROM gw_output_schemas"
        " WHERE schema_id=? AND status='active'",
        ("ops.event_plan",)).fetchone()[0]
    assert active_count == 1
    assert resolve_active(conn, "ops.event_plan")["version"] == 2


def test_activate_via_http_retires_old(client, v1, v2):
    assert client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})[0] == 201
    assert client.post(
        "/api/gw/schemas/ops.event_plan/versions/1/activate", {})[0] == 200
    assert client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 2, "json_schema": v2})[0] == 201
    status, body = client.post(
        "/api/gw/schemas/ops.event_plan/versions/2/activate", {})
    assert status == 200, body
    assert body["status"] == "active"
    status, body = client.get("/api/gw/schemas?schema_id=ops.event_plan")
    assert status == 200
    by_version = {v["version"]: v["status"] for v in body["versions"]}
    assert by_version == {1: "retired", 2: "active"}, by_version
    assert [v for v in body["versions"] if v["status"] == "active"] != []
    assert len([v for v in body["versions"] if v["status"] == "active"]) == 1


def test_activate_third_version_retires_second(conn, v1, v2):
    v3 = dict(v2)
    v3["required"] = ["title", "date", "venue", "budget_cents"]
    v3["properties"] = dict(v2["properties"])
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    create_version(conn, "ops.event_plan", 2, v2, "v2", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 2, role="gateway_admin")
    create_version(conn, "ops.event_plan", 3, v3, "v3", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 3, role="gateway_admin")
    rows = {r["version"]: r["status"] for r in list_versions(conn, "ops.event_plan")}
    assert rows == {1: "retired", 2: "retired", 3: "active"}, rows


def test_non_admin_activate_returns_403(client, v1):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    status, body = client.post(
        "/api/gw/schemas/ops.event_plan/versions/1/activate", {}, role="member")
    assert status == 403, body
