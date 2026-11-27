# 验收证据（ClawHunt #2139，S5-GW-021）

AC 原文（平台实读，见工作目录 `2139-ac.txt`）：

1. 提交不符合 draft 2020-12 元模式的 schema 返回 400 且指明出错位置（接口测试）
2. 启用新版本后旧版本状态变为 retired，同一 schema_id 只有 1 个 active（数据库断言）
3. 激活响应列出相对上一版新增与删除的必填字段（接口测试）
4. 调用日志中记录了本次使用的 schema_version（集成测试）

## 逐条对照

| AC | 覆盖测试 | 实测结果 |
| --- | --- | --- |
| AC1 | `tests/test_ac1_invalid_schema_400.py` 6 项 | 非法夹具返回 400，`location` 为 `$.properties.title.type`；`{"type": 123}` 返回 400，`location` 为 `$.type`；合法 v1 返回 201；非法未入库；非管理员/无角色返回 403 |
| AC2 | `tests/test_ac2_activate_retires_old.py` 4 项 | 激活 v2 后数据库断言 `{1: retired, 2: active}`，active 计数为 1；HTTP 激活同样；连激三版后 `{1: retired, 2: retired, 3: active}`；非管理员激活 403 |
| AC3 | `tests/test_ac3_activate_diff.py` 4 项 | 激活 v2 响应 `added_required=["budget_cents"]`、`removed_required=[]`、`retired_version=1`；v3 响应 `removed_required=["venue", "budget_cents"]`；首版激活无上一版，`added_required` 为全部必填字段、`removed_required` 为空；激活不存在的版本 404 |
| AC4 | `tests/test_ac4_call_log_schema_version.py` 4 项 | v1 调用记 `schema_version=1`，v2 调用记 `schema_version=2`；缺必填字段的调用 `valid=false` 但日志仍记 `schema_version=2`；数据库日志行 `schema_version=1, payload_valid=1`；无 active 时调用 404 |

## 自测

- `bash setup.sh`：演示、pytest、变异自证、MANIFEST 核验四步全过，打印 `SELFTEST: PASS`。
- 变异自证（`scripts/mutation_check.py`）：A 相原样 AC2 测试通过；B 相禁用退役旧版后 AC2 测试变红且失败原因与退役逻辑相关；C 相变异前后示例 schema SHA256 一致。打印 `MUTATION CHECK: PASS`。
- MANIFEST：`sha256sum -c MANIFEST` 全 OK（清单不含 MANIFEST 自身与自测输出日志 `evidence/selftest-setup-sh-20261127.log`，后者写入即改变自身哈希，无法列入清单自证；该日志仍在仓内，README 已写明）。
- 全新克隆重跑验证：克隆后 `bash setup.sh` 须同样打印 `SELFTEST: PASS`（验证日志见工作目录 `2139-clone-verify-20261127.log`）。

## 实测日志原文

见 `evidence/`：`pytest-20261127.log`、`mutation-20261127.log`、`selftest-setup-sh-20261127.log`、`demo-20261127.log`。
