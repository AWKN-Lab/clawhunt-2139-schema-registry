-- ClawHunt #2139（S5-GW-021）迁移：gw_output_schemas 注册表
-- 生产库 PostgreSQL 16。样品用 SQLite 跑同一套规则（见
-- src/schema_registry/registry.py 的 INIT_SQL，口径一致）。
-- 业务表统一字段：id(UUID)、org_id、site_id、created_at、created_by、
-- updated_at、deleted_at（软删除）；金额一律以“分”存整数。

CREATE TABLE IF NOT EXISTS gw_output_schemas (
    id UUID PRIMARY KEY,
    org_id UUID NOT NULL,
    site_id UUID NOT NULL,
    schema_id TEXT NOT NULL,          -- 如 ops.event_plan
    version INTEGER NOT NULL,         -- 整数版本
    json_schema JSONB NOT NULL,       -- draft 2020-12 的 schema 本身
    status TEXT NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft', 'active', 'retired')),
    changelog TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    deleted_at TIMESTAMPTZ,
    UNIQUE (schema_id, version)
);

-- 同一 schema_id 只能有 1 个 active：部分唯一索引兜底，
-- 激活事务里先把旧 active 置 retired 再激活新版。
CREATE UNIQUE INDEX IF NOT EXISTS uq_gw_output_schemas_one_active
    ON gw_output_schemas (schema_id) WHERE status = 'active';

-- 调用日志：每次调用记本次使用的 schema_version（AC4）。
CREATE TABLE IF NOT EXISTS gw_call_logs (
    id UUID PRIMARY KEY,
    org_id UUID NOT NULL,
    site_id UUID NOT NULL,
    schema_id TEXT NOT NULL,
    schema_version INTEGER NOT NULL,
    payload_valid BOOLEAN NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_by TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gw_call_logs_schema
    ON gw_call_logs (schema_id, created_at);
