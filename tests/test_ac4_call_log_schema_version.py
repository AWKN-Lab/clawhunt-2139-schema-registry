"""AC4：调用日志中记录了本次使用的 schema_version（集成测试）。"""

from __future__ import annotations

from schema_registry.registry import (
    activate_version,
    call_with_schema,
    create_version,
    list_call_logs,
)


def _payload_v1():
    return {"title": "春季产业对接会", "date": "2027-03-18", "venue": "演示厅 A"}


def test_call_log_records_schema_version(client, v1, v2):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    client.post("/api/gw/schemas/ops.event_plan/versions/1/activate", {})
    status, body = client.post("/api/gw/call", {
        "schema_id": "ops.event_plan", "payload": _payload_v1()})
    assert status == 200, body
    assert body["schema_version"] == 1
    assert body["valid"] is True

    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 2, "json_schema": v2})
    client.post("/api/gw/schemas/ops.event_plan/versions/2/activate", {})
    status, body = client.post("/api/gw/call", {
        "schema_id": "ops.event_plan",
        "payload": dict(_payload_v1(), budget_cents=120000)})
    assert status == 200, body
    assert body["schema_version"] == 2
    assert body["valid"] is True

    status, body = client.get("/api/gw/calls?schema_id=ops.event_plan")
    assert status == 200
    assert [c["schema_version"] for c in body["calls"]] == [1, 2], body


def test_invalid_payload_still_logs_schema_version(client, v1, v2):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    client.post("/api/gw/schemas/ops.event_plan/versions/1/activate", {})
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 2, "json_schema": v2})
    client.post("/api/gw/schemas/ops.event_plan/versions/2/activate", {})
    # v2 要求 budget_cents 必填：缺失时 valid 为 False，但日志仍须记 schema_version=2。
    status, body = client.post("/api/gw/call", {
        "schema_id": "ops.event_plan", "payload": _payload_v1()})
    assert status == 200, body
    assert body["schema_version"] == 2
    assert body["valid"] is False
    assert body["errors"], body
    status, body = client.get("/api/gw/calls?schema_id=ops.event_plan")
    assert status == 200
    assert len(body["calls"]) == 1
    assert body["calls"][0]["schema_version"] == 2
    assert body["calls"][0]["payload_valid"] == 0


def test_call_log_rows_in_db(conn, v1):
    create_version(conn, "ops.event_plan", 1, v1, "首版", role="gateway_admin")
    activate_version(conn, "ops.event_plan", 1, role="gateway_admin")
    call_with_schema(conn, "ops.event_plan", _payload_v1())
    logs = list_call_logs(conn, "ops.event_plan")
    assert len(logs) == 1
    assert logs[0]["schema_id"] == "ops.event_plan"
    assert logs[0]["schema_version"] == 1
    assert logs[0]["payload_valid"] == 1


def test_call_without_active_version_returns_404(client, v1):
    client.post("/api/gw/schemas", {
        "schema_id": "ops.event_plan", "version": 1, "json_schema": v1})
    status, body = client.post("/api/gw/call", {
        "schema_id": "ops.event_plan", "payload": _payload_v1()})
    assert status == 404, body
    assert body["error"] == "no_active_version"
