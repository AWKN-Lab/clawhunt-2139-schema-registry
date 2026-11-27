# 会员空间平台 · AI 输出 JSON Schema 注册表（S5-GW-021）

ClawHunt #2139 样品仓库：`gw_output_schemas` 注册表——版本、启用与功能绑定。

## 一键复跑

```bash
bash setup.sh
```

全部通过时打印 `SELFTEST: PASS`（演示 -> pytest -> 变异自证 -> 清单核验）。

## 结构

| 路径 | 说明 |
| --- | --- |
| `src/schema_registry/registry.py` | 核心逻辑：元模式校验、新建版本、激活退役、必填字段增删摘要、调用日志 |
| `src/schema_registry/app.py` | HTTP 接口（标准库实现，路由与响应口径同生产 FastAPI 形态） |
| `migrations/0001_create_gw_output_schemas.sql` | 生产库 PostgreSQL 16 建表迁移 |
| `examples/ops.event_plan.v1.json` | 虚构示例 schema v1（必填 title、date、venue） |
| `examples/ops.event_plan.v2.json` | 虚构示例 schema v2（新增必填 budget_cents） |
| `fixtures/invalid-not-a-schema.json` | 非法 schema 夹具（title 的 type 写了非法类型名） |
| `tests/` | pytest 测试：AC1 6 项、AC2 4 项、AC3 4 项、AC4 4 项、单元 8 项 |
| `scripts/demo.py` | 演示：建版、激活、非法拦截、调用 |
| `scripts/mutation_check.py` | 变异自证：禁用退役旧版后 AC2 测试必须变红 |
| `evidence/` | 实测输出原文（pytest 日志、变异日志、自测日志） |
| `MANIFEST` | 清单：除自身与生成物外全部文件 SHA256 |

## 接口

写接口须带请求头 `X-Role: gateway_admin`，否则 403。身份与角色来自
S2-IAM，本样品用请求头作接口桩；生产对接时把 `app.py` 的 `_role()`
换成 S2-IAM 的角色解析，路由与响应不动。

| 方法与路径 | 说明 | 成功 | 失败 |
| --- | --- | --- | --- |
| `POST /api/gw/schemas` | 新建版本 `{schema_id, version, json_schema, changelog?}` | 201，版本行 | 400（schema 不符 draft 2020-12 元模式，响应含 `location` 指明出错位置）、403、409（版本已存在） |
| `POST /api/gw/schemas/{schema_id}/versions/{version}/activate` | 启用版本，旧 active 置 retired | 200，含 `added_required` / `removed_required` / `retired_version` | 403、404 |
| `GET /api/gw/schemas?schema_id=` | 按 schema_id 列出全部版本 | 200 | 400（缺 schema_id） |
| `POST /api/gw/call`（演示口） | 按当前 active 版本校验 payload，写调用日志 | 200，含 `schema_version` 与 `valid` | 404（无 active 版本） |
| `GET /api/gw/calls?schema_id=`（演示口） | 调用日志列表 | 200 | 400（缺 schema_id） |

启动服务：

```bash
PYTHONPATH=src python3 -m schema_registry.app --db registry.db --port 8765
```

## 规则

- 表 `gw_output_schemas`：`schema_id`（如 `ops.event_plan`）、`version`（整数）、
  `json_schema`（JSONB）、`status`（draft / active / retired）、`changelog`，
  `(schema_id, version)` 唯一；另有部分唯一索引保证同一 `schema_id`
  只能有 1 个 active（生产迁移与样品 SQLite 口径一致）。
- 新建版本前用 draft 2020-12 元模式校验 schema 本身；非法返回 400，
  响应含 `location`（JSON Path，如 `$.properties.title.type`）与中文说明。
- 激活是同一事务：先把旧 active 置 retired，再激活新版；激活响应列出
  相对上一版（激活前 active 的版本；若无，则为小于该版本号的最大版本）
  的必填字段新增与删除摘要；上一版不存在时，新增即新版全部必填字段。
- 功能路由通过 `schema_id` 引用：调用时解析当前 active 版本，并把
  `schema_version` 写入调用日志 `gw_call_logs` 与后续草稿（草稿写入
  由调用方按日志里的版本引用，不在本单接口内）。
- 只用虚构测试数据，不出现客户名称与任何真实个人信息。

## 对接点（中标后由核心团队确认）

- 真实表名与 DSN：生产为 PostgreSQL 16，样品用 SQLite 同形替身；
  把 `registry.connect` 换成真实库连接、SQL 方言按 PostgreSQL 复核。
- S2-IAM 角色解析：把 `X-Role` 请求头桩换成真实身份校验。
- FastAPI 落库：把 `app.py` 的路由与响应原样搬到 FastAPI，
  `registry.py` 不用改。
- 后续草稿引用版本：调用方按调用日志的 `schema_version` 写草稿。

## 数据与保密

只用虚构测试数据（`examples/` 与 `fixtures/` 均为虚构的活动方案 schema），
交付物不出现客户名称与任何真实个人信息。
