"""AI 输出 JSON Schema 注册表：核心逻辑（ClawHunt #2139，S5-GW-021）。

本模块是生产形态的同形替身：生产用 PostgreSQL 16 + JSONB（见
migrations/0001_create_gw_output_schemas.sql），样品用 SQLite 验证同一套
规则逻辑；表结构、唯一约束与状态机口径一致。

规则（与任务范围逐条对应）：
- 表 gw_output_schemas：schema_id、version（整数）、json_schema、
  status（draft / active / retired）、changelog，(schema_id, version) 唯一。
- 同一 schema_id 只能有 1 个 active：除代码层在激活事务里先退役旧版，
  还建了部分唯一索引（status='active' 时唯一），数据库层面兜底。
- 新建版本前用 JSON Schema draft 2020-12 元模式校验 schema 本身，
  非法返回 400 并给出出错位置（见 validate_against_metaschema）。
- 仅网关管理员可写：写操作须 role == 'gateway_admin'，否则 403。
  身份与角色来自 S2-IAM，本样品用 X-Role 请求头作接口桩（见 app.py）。
- 调用时解析当前 active 版本，并把 schema_version 写入调用日志
  gw_call_logs（AC4）。
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone

import jsonschema
from jsonschema import Draft202012Validator

ADMIN_ROLE = "gateway_admin"

SCHEMA_STATUSES = ("draft", "active", "retired")

INIT_SQL = """
CREATE TABLE IF NOT EXISTS gw_output_schemas (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL DEFAULT 'org-demo',
    site_id TEXT NOT NULL DEFAULT 'site-demo',
    schema_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    json_schema TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    changelog TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'gateway-admin-demo',
    updated_at TEXT NOT NULL,
    deleted_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gw_output_schemas_id_version
    ON gw_output_schemas (schema_id, version);
CREATE UNIQUE INDEX IF NOT EXISTS uq_gw_output_schemas_one_active
    ON gw_output_schemas (schema_id) WHERE status = 'active';
CREATE TABLE IF NOT EXISTS gw_call_logs (
    id TEXT PRIMARY KEY,
    org_id TEXT NOT NULL DEFAULT 'org-demo',
    site_id TEXT NOT NULL DEFAULT 'site-demo',
    schema_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    payload_valid INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL DEFAULT 'gateway-demo'
);
"""


class RegistryError(Exception):
    """带 HTTP 状态码的注册表错误（app.py 直接映射为响应码）。"""

    def __init__(self, status: int, code: str, message: str, location: str | None = None):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.location = location


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(INIT_SQL)
    conn.commit()


def connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    init_db(conn)
    return conn


def _require_admin(role: str | None) -> None:
    if role != ADMIN_ROLE:
        raise RegistryError(403, "forbidden", "仅网关管理员可写（S2-IAM 角色校验桩）")


def validate_against_metaschema(schema: object) -> list[dict]:
    """用 draft 2020-12 元模式校验 schema 本身。

    返回错误列表，每项含 message 与 location（JSON Path，如
    $.properties.title.type）；合法返回空列表。
    """
    errors = []
    for err in sorted(_iter_meta_errors(schema), key=lambda e: e.json_path):
        errors.append({"message": err.message, "location": err.json_path})
    return errors


def _iter_meta_errors(schema: object):
    """对 schema 跑元模式校验，逐条产出错误（含出错位置）。"""
    try:
        Draft202012Validator.check_schema(schema)
    except jsonschema.SchemaError:
        # check_schema 只抛第一条；用 iter_errors 补全全部错误。
        yield from Draft202012Validator(Draft202012Validator.META_SCHEMA).iter_errors(schema)
        return
    return
    yield  # pragma: no cover - 生成器形态保持


def required_fields(schema: dict) -> list[str]:
    req = schema.get("required", [])
    return list(req) if isinstance(req, list) else []


def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    d["json_schema"] = json.loads(d["json_schema"])
    return d


def create_version(conn: sqlite3.Connection, schema_id: str, version: int,
                   json_schema: dict, changelog: str = "",
                   created_by: str = "gateway-admin-demo",
                   role: str | None = None) -> dict:
    """新建一个版本（状态 draft）。非法 schema 返回 400 并指明位置。"""
    _require_admin(role)
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise RegistryError(400, "invalid_version", "version 须为大于 0 的整数")
    if not isinstance(json_schema, dict):
        raise RegistryError(400, "invalid_schema", "json_schema 须为 JSON 对象",
                            location="$")
    meta_errors = validate_against_metaschema(json_schema)
    if meta_errors:
        first = meta_errors[0]
        raise RegistryError(
            400, "invalid_schema",
            "schema 不符合 draft 2020-12 元模式：%s（位置 %s）"
            % (first["message"], first["location"]),
            location=first["location"])
    now = utcnow()
    try:
        conn.execute(
            "INSERT INTO gw_output_schemas"
            " (id, schema_id, version, json_schema, status, changelog,"
            "  created_at, created_by, updated_at)"
            " VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?)",
            (str(uuid.uuid4()), schema_id, version, json.dumps(json_schema, ensure_ascii=False),
             changelog, now, created_by, now))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise RegistryError(409, "version_exists",
                            "版本已存在：%s v%d" % (schema_id, version))
    row = conn.execute(
        "SELECT * FROM gw_output_schemas WHERE schema_id=? AND version=?",
        (schema_id, version)).fetchone()
    return _row_to_dict(row)


def list_versions(conn: sqlite3.Connection, schema_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM gw_output_schemas WHERE schema_id=? AND deleted_at IS NULL"
        " ORDER BY version ASC", (schema_id,)).fetchall()
    return [_row_to_dict(r) for r in rows]


def get_version(conn: sqlite3.Connection, schema_id: str, version: int) -> dict | None:
    row = conn.execute(
        "SELECT * FROM gw_output_schemas WHERE schema_id=? AND version=?"
        " AND deleted_at IS NULL", (schema_id, version)).fetchone()
    return _row_to_dict(row) if row is not None else None


def resolve_active(conn: sqlite3.Connection, schema_id: str) -> dict | None:
    """解析当前 active 版本；无 active 返回 None。"""
    row = conn.execute(
        "SELECT * FROM gw_output_schemas WHERE schema_id=? AND status='active'"
        " AND deleted_at IS NULL", (schema_id,)).fetchone()
    return _row_to_dict(row) if row is not None else None


def activate_version(conn: sqlite3.Connection, schema_id: str, version: int,
                     role: str | None = None) -> dict:
    """启用指定版本：旧 active 置为 retired，新版置为 active。

    返回激活结果，含相对上一版（激活前 active 的版本；若无，则为
    小于该版本号的最大版本）的必填字段新增与删除摘要。上一版不
    存在时，上一版必填视为空集，新增即新版全部必填字段。
    """
    _require_admin(role)
    target = get_version(conn, schema_id, version)
    if target is None:
        raise RegistryError(404, "version_not_found",
                            "版本不存在：%s v%d" % (schema_id, version))
    previous = resolve_active(conn, schema_id)
    if previous is not None and previous["version"] == version:
        return {"schema_id": schema_id, "version": version, "status": "active",
                "added_required": [], "removed_required": [],
                "retired_version": None, "previous_version": version}
    if previous is None:
        row = conn.execute(
            "SELECT * FROM gw_output_schemas WHERE schema_id=? AND version<?"
            " AND deleted_at IS NULL ORDER BY version DESC LIMIT 1",
            (schema_id, version)).fetchone()
        previous = _row_to_dict(row) if row is not None else None
    prev_required = required_fields(previous["json_schema"]) if previous else []
    new_required = required_fields(target["json_schema"])
    added = [f for f in new_required if f not in prev_required]
    removed = [f for f in prev_required if f not in new_required]
    retired_version = previous["version"] if previous is not None and previous["status"] == "active" else None
    now = utcnow()
    try:
        # 退役旧 active，再激活新版；同一事务内完成，部分唯一索引兜底。
        conn.execute(
            "UPDATE gw_output_schemas SET status='retired', updated_at=?"
            " WHERE schema_id=? AND status='active'", (now, schema_id))
        conn.execute(
            "UPDATE gw_output_schemas SET status='active', updated_at=?"
            " WHERE schema_id=? AND version=?", (now, schema_id, version))
        conn.commit()
    except sqlite3.IntegrityError:
        conn.rollback()
        raise RegistryError(409, "active_conflict", "同一 schema_id 已有其他 active 版本")
    return {"schema_id": schema_id, "version": version, "status": "active",
            "added_required": added, "removed_required": removed,
            "retired_version": retired_version,
            "previous_version": previous["version"] if previous else None}


def call_with_schema(conn: sqlite3.Connection, schema_id: str, payload: dict,
                     created_by: str = "gateway-demo") -> dict:
    """模拟一次网关调用：解析当前 active 版本校验 payload，并写调用日志。

    调用日志 gw_call_logs 逐条记录本次使用的 schema_version（AC4），
    无论 payload 是否通过校验都记（payload_valid 区分）。
    """
    active = resolve_active(conn, schema_id)
    if active is None:
        raise RegistryError(404, "no_active_version",
                            "无可用 active 版本：%s" % schema_id)
    schema = active["json_schema"]
    validator = Draft202012Validator(schema)
    errors = [{"message": e.message, "location": e.json_path}
              for e in sorted(validator.iter_errors(payload), key=lambda e: e.json_path)]
    valid = not errors
    conn.execute(
        "INSERT INTO gw_call_logs (id, schema_id, schema_version, payload_valid,"
        " created_at, created_by) VALUES (?, ?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), schema_id, active["version"], 1 if valid else 0,
         utcnow(), created_by))
    conn.commit()
    return {"schema_id": schema_id, "schema_version": active["version"],
            "valid": valid, "errors": errors}


def list_call_logs(conn: sqlite3.Connection, schema_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM gw_call_logs WHERE schema_id=? ORDER BY created_at ASC",
        (schema_id,)).fetchall()
    return [dict(r) for r in rows]
