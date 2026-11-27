"""变异自证：把“激活时退役旧 active”这一步禁用后，AC2 测试必须变红。

做法：把仓库 src + tests 复制到临时目录，在副本的 registry.py 里把
退役旧版的 UPDATE 语句换成空操作，再对副本跑 AC2 测试文件：
- B 相（变异后）：测试必须失败（旧版仍为 active，断言被触发）；
- A 相（原样）：同一测试必须通过；
- C 相：变异前后 examples/ops.event_plan.v2.json 的 SHA256 必须一致，
  证明变异只动了判定逻辑，没动测试数据。

任一相不符即打印 MUTATION CHECK: FAIL 并退出非零。
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEST_FILE = "tests/test_ac2_activate_retires_old.py"
TARGET = "UPDATE gw_output_schemas SET status='retired', updated_at=?"
REPLACEMENT = "-- MUTATED: retire step disabled"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_pytest(cwd: Path, python: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(cwd / "src")
    env["TMPDIR"] = os.environ.get("TMPDIR", "/tmp")
    return subprocess.run(
        [python, "-m", "pytest", "-q", TEST_FILE],
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=300)


def main() -> int:
    python = sys.executable
    v2_before = sha256(ROOT / "examples" / "ops.event_plan.v2.json")
    print("A 相：原样跑 AC2 测试（应通过）")
    res_a = run_pytest(ROOT, python)
    print(res_a.stdout.strip().splitlines()[-1] if res_a.stdout.strip() else res_a.stderr[-500:])
    if res_a.returncode != 0:
        print("MUTATION CHECK: FAIL（A 相原样测试未通过）")
        print(res_a.stdout[-2000:])
        print(res_a.stderr[-2000:])
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        mutated = Path(tmp) / "mutated"
        shutil.copytree(ROOT, mutated, ignore=shutil.ignore_patterns(
            ".venv", "__pycache__", ".pytest_cache", "evidence", ".git"))
        target_file = mutated / "src" / "schema_registry" / "registry.py"
        text = target_file.read_text(encoding="utf-8")
        assert TARGET in text, "变异锚点未找到，registry.py 已变，请同步更新本脚本"
        target_file.write_text(text.replace(TARGET, REPLACEMENT, 1), encoding="utf-8")
        print("B 相：禁用退役旧版后跑 AC2 测试（应失败）")
        res_b = run_pytest(mutated, python)
        tail = (res_b.stdout.strip().splitlines() or [""]) [-1]
        print(tail)
        if res_b.returncode == 0:
            print("MUTATION CHECK: FAIL（B 相变异后测试仍通过，测试未覆盖退役逻辑）")
            return 1
        if "retired" not in res_b.stdout and "active" not in res_b.stdout:
            print("MUTATION CHECK: FAIL（B 相失败原因与退役逻辑无关）")
            print(res_b.stdout[-2000:])
            return 1
    v2_after = sha256(ROOT / "examples" / "ops.event_plan.v2.json")
    print("C 相：变异前后示例 schema SHA256 一致：%s" % (v2_before == v2_after))
    print("  v2 SHA256:", v2_before)
    if v2_before != v2_after:
        print("MUTATION CHECK: FAIL（C 相示例数据被改动）")
        return 1
    print("MUTATION CHECK: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
