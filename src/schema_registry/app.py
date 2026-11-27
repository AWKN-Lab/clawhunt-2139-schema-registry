"""注册表 HTTP 接口（ClawHunt #2139，S5-GW-021）。

只用标准库 http.server 实现任务范围里的三个接口（生产形态为
FastAPI，路由与响应口径一致，见 README 的对接点说明）：

- POST /api/gw/schemas
  新建版本。请求体 {schema_id, version, json_schema, changelog?}。
  保存前用 draft 2020-12 元模式校验 schema 本身，非法返回 400 并在
  响应里给出出错位置（error.location，如 $.properties.title.type）。
  仅网关管理员可写：须带请求头 X-Role: gateway_admin，否则 403。
- POST /api/gw/schemas/{schema_id}/versions/{version}/activate
  启用版本：旧 active 置为 retired；响应列出相对上一版新增与删除的
  必填字段（added_required / removed_required）。仅管理员可写。
- GET /api/gw/schemas?schema_id=
  按 schema_id 列出全部版本（draft / active / retired）。

演示用附加接口（AC4 调用日志的验证口）：
- POST /api/gw/call {schema_id, payload}
  按当前 active 版本校验 payload，并把本次使用的 schema_version
  写入调用日志；响应含 schema_version 与 valid。
- GET /api/gw/calls?schema_id= 调用日志列表。

身份说明：S2-IAM 是本单依赖，本样品用 X-Role 请求头作接口桩；
生产对接时把 _role() 换成 S2-IAM 的角色解析，路由与响应不动。
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .registry import (
    ADMIN_ROLE,
    RegistryError,
    activate_version,
    call_with_schema,
    connect,
    create_version,
    list_call_logs,
    list_versions,
)


def _role(handler: BaseHTTPRequestHandler) -> str | None:
    return handler.headers.get("X-Role")


class RegistryHandler(BaseHTTPRequestHandler):
    db_path: str = "registry.db"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:  # 保持测试输出干净
        pass

    # -- plumbing -----------------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        return connect(self.db_path)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            body = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise RegistryError(400, "invalid_json", "请求体不是合法 JSON")
        if not isinstance(body, dict):
            raise RegistryError(400, "invalid_json", "请求体须为 JSON 对象")
        return body

    def _send(self, status: int, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _handle(self, fn) -> None:
        try:
            status, payload = fn()
        except RegistryError as exc:
            payload = {"error": exc.code, "message": exc.message}
            if exc.location is not None:
                payload["location"] = exc.location
            self._send(exc.status, payload)
            return
        except Exception as exc:  # pragma: no cover - 防御分支
            self._send(500, {"error": "internal_error", "message": str(exc)})
            return
        self._send(status, payload)

    # -- routes -------------------------------------------------------
    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path

        def create():
            body = self._read_json()
            with self._conn() as conn:
                row = create_version(
                    conn,
                    schema_id=body.get("schema_id", ""),
                    version=body.get("version"),
                    json_schema=body.get("json_schema"),
                    changelog=body.get("changelog", ""),
                    role=_role(self),
                )
            return 201, row

        def activate(schema_id: str, version: int):
            with self._conn() as conn:
                result = activate_version(conn, schema_id, version, role=_role(self))
            return 200, result

        def call():
            body = self._read_json()
            with self._conn() as conn:
                result = call_with_schema(
                    conn, schema_id=body.get("schema_id", ""),
                    payload=body.get("payload", {}))
            return 200, result

        m = re.fullmatch(r"/api/gw/schemas/([^/]+)/versions/(\d+)/activate", path)
        if path == "/api/gw/schemas":
            self._handle(create)
        elif m:
            self._handle(lambda: activate(m.group(1), int(m.group(2))))
        elif path == "/api/gw/call":
            self._handle(call)
        else:
            self._send(404, {"error": "not_found", "message": "未知接口：%s" % path})

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        def list_schemas():
            schema_id = (query.get("schema_id") or [""])[0]
            if not schema_id:
                raise RegistryError(400, "missing_schema_id", "须传 schema_id 查询参数")
            with self._conn() as conn:
                rows = list_versions(conn, schema_id)
            return 200, {"schema_id": schema_id, "versions": rows}

        def list_calls():
            schema_id = (query.get("schema_id") or [""])[0]
            if not schema_id:
                raise RegistryError(400, "missing_schema_id", "须传 schema_id 查询参数")
            with self._conn() as conn:
                rows = list_call_logs(conn, schema_id)
            return 200, {"schema_id": schema_id, "calls": rows}

        if parsed.path == "/api/gw/schemas":
            self._handle(list_schemas)
        elif parsed.path == "/api/gw/calls":
            self._handle(list_calls)
        elif parsed.path == "/health":
            self._send(200, {"status": "ok"})
        else:
            self._send(404, {"error": "not_found", "message": "未知接口：%s" % parsed.path})


def make_server(db_path: str, host: str = "127.0.0.1", port: int = 0) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (RegistryHandler,), {"db_path": db_path})
    server = ThreadingHTTPServer((host, port), handler)
    server.daemon_threads = True
    return server


def serve_in_thread(db_path: str):
    """测试用：在临时端口起服务，返回 (server, thread, base_url)。"""
    server = make_server(db_path)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address[:2]
    return server, thread, "http://%s:%d" % (host, port)


def main() -> int:
    parser = argparse.ArgumentParser(description="JSON Schema 注册表样品服务")
    parser.add_argument("--db", default="registry.db")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = make_server(args.db, args.host, args.port)
    print("schema registry listening on http://%s:%d (db=%s)"
          % (args.host, args.port, args.db))
    print("写接口须带请求头 X-Role: %s" % ADMIN_ROLE)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
