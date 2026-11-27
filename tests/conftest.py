"""pytest 共享夹具：临时库、示例 schema、HTTP 测试客户端。"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from schema_registry.app import serve_in_thread  # noqa: E402
from schema_registry.registry import connect  # noqa: E402

ADMIN = "gateway_admin"
ROOT = Path(__file__).resolve().parents[1]


def load_example(name: str) -> dict:
    return json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))


def load_fixture(name: str) -> dict:
    return json.loads((ROOT / "fixtures" / name).read_text(encoding="utf-8"))


@pytest.fixture()
def conn(tmp_path):
    c = connect(str(tmp_path / "test.db"))
    yield c
    c.close()


@pytest.fixture()
def v1():
    return load_example("ops.event_plan.v1.json")


@pytest.fixture()
def v2():
    return load_example("ops.event_plan.v2.json")


@pytest.fixture()
def invalid_schema():
    return load_fixture("invalid-not-a-schema.json")


class Client:
    """最小 HTTP 客户端：返回 (status, json_dict)。"""

    def __init__(self, base_url: str):
        self.base_url = base_url

    def request(self, method: str, path: str, body: dict | None = None,
                role: str | None = ADMIN):
        headers = {"Content-Type": "application/json"}
        if role is not None:
            headers["X-Role"] = role
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base_url + path, data=data,
                                     method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status, json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode())

    def post(self, path: str, body: dict, role: str | None = ADMIN):
        return self.request("POST", path, body, role)

    def get(self, path: str):
        return self.request("GET", path)


@pytest.fixture()
def client(tmp_path):
    server, _thread, base_url = serve_in_thread(str(tmp_path / "api.db"))
    yield Client(base_url)
    server.shutdown()
    server.server_close()
