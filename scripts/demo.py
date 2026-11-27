"""一键自测的演示脚本：建 v1、激活 v1、建 v2、激活 v2、调一次。

打印每一步的关键结果，供 setup.sh 核对：
- v2 激活后 v1 为 retired，同一 schema_id 只有 1 个 active；
- 激活响应含 added_required=["budget_cents"]、removed_required=[]；
- 调用日志记的 schema_version == 2。
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from schema_registry.registry import (  # noqa: E402
    activate_version,
    call_with_schema,
    connect,
    create_version,
    list_versions,
    resolve_active,
)

ADMIN = "gateway_admin"


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    v1 = json.loads((root / "examples" / "ops.event_plan.v1.json").read_text())
    v2 = json.loads((root / "examples" / "ops.event_plan.v2.json").read_text())
    invalid = json.loads((root / "fixtures" / "invalid-not-a-schema.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(str(Path(tmp) / "demo.db"))
        create_version(conn, "ops.event_plan", 1, v1, "首版", role=ADMIN)
        print("created ops.event_plan v1 (draft)")
        r1 = activate_version(conn, "ops.event_plan", 1, role=ADMIN)
        print("activated v1:", json.dumps(r1, ensure_ascii=False))
        create_version(conn, "ops.event_plan", 2, v2, "新增必填字段 budget_cents", role=ADMIN)
        print("created ops.event_plan v2 (draft)")
        try:
            create_version(conn, "ops.event_plan", 3, invalid, "非法示例", role=ADMIN)
        except Exception as exc:  # noqa: BLE001 - 演示：非法 schema 必须被拦
            print("invalid schema rejected (400 expected):", exc)
        else:
            print("ERROR: 非法 schema 未被拦下")
            return 1
        r2 = activate_version(conn, "ops.event_plan", 2, role=ADMIN)
        print("activated v2:", json.dumps(r2, ensure_ascii=False))
        versions = {v["version"]: v["status"] for v in list_versions(conn, "ops.event_plan")}
        print("versions:", json.dumps(versions, ensure_ascii=False))
        assert versions == {1: "retired", 2: "active"}, versions
        assert r2["added_required"] == ["budget_cents"], r2
        assert r2["removed_required"] == [], r2
        assert r2["retired_version"] == 1, r2
        call = call_with_schema(conn, "ops.event_plan",
                                {"title": "春季产业对接会", "date": "2027-03-18",
                                 "venue": "演示厅 A", "budget_cents": 120000})
        print("call:", json.dumps(call, ensure_ascii=False))
        assert call["schema_version"] == 2 and call["valid"] is True, call
        assert resolve_active(conn, "ops.event_plan")["version"] == 2
        print("DEMO: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
