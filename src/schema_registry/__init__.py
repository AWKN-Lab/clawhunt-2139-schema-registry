"""ClawHunt #2139（S5-GW-021）AI 输出 JSON Schema 注册表样品。"""

from .registry import (
    ADMIN_ROLE,
    activate_version,
    call_with_schema,
    create_version,
    list_call_logs,
    list_versions,
)

__all__ = [
    "ADMIN_ROLE",
    "activate_version",
    "call_with_schema",
    "create_version",
    "list_call_logs",
    "list_versions",
]
