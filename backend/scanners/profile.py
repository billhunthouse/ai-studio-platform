"""扫描画像 scan_profile（P1 去硬编码）。

仓库级扫描知识配置：模块→服务映射、数据库名、schema 映射、鉴权前缀、
资源中文词典、页面模块同义词。默认值保持既有行为（示例电商仓）；
每个仓库可通过 repo.scanProfile（JSON）覆盖——换仓不再改代码。

边界：语言/框架知识在 lang_specs.py；本模块是"这个仓库长什么样"的知识。
前端在「仓库接入 → 扫描配置」编辑，后端经 PUT /repos/{id}/profile 保存。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

# 默认画像 = 既有硬编码值原样保留（保证存量项目行为不变；新仓库按需覆盖）
_DEFAULT_MODULE_SERVICES: dict[str, str] = {
    "shang-commerce": "commerce-service",
    "shang-identity": "identity-service",
    "shang-customerservice": "customer-service",
    "shang-common": "common",
    "shang-gateway": "gateway",
    "shang-admin-web": "admin-web",
}
_DEFAULT_MODULE_SCHEMAS: dict[str, str] = {
    "shang-commerce": "commerce",
    "shang-identity": "identity",
    "shang-customerservice": "public",
}

# repo.scanProfile 允许的键（API 入参校验用）
PROFILE_KEYS = ("database", "moduleServices", "moduleSchemas",
                "adminPrefix", "resourceCn", "pageAliases")


@dataclass(frozen=True)
class ScanProfile:
    # 表 ID 前缀与 database_name。默认 shang_mall 仅为兼容存量数据 ID；
    # 新仓库应显式配置（如 acme_mall），改它会改变表 ID（旧行标 stale）
    database: str = "shang_mall"
    module_services: Mapping[str, str] = field(default_factory=dict)
    module_schemas: Mapping[str, str] = field(default_factory=dict)
    # 鉴权推断：路径前缀 → login:admin（其余登录接口为 login:customer）
    admin_prefix: str = "/admin/"
    # 资源/模块 → 中文名（叠加在内置词典之上）
    resource_cn: Mapping[str, str] = field(default_factory=dict)
    # 页面路径首段 → 挖掘模块 key 的同义词桥接（叠加在内置表之上）
    page_aliases: Mapping[str, list[str]] = field(default_factory=dict)

    def service_for(self, module: str) -> str:
        """模块 → 服务名：显式映射优先，其次通用启发式（不含任何仓库特定假设）。"""
        if module in self.module_services:
            return self.module_services[module]
        if not module:
            return ""
        if module.endswith("-service"):
            return module
        # 多段模块名取末段（shang-commerce → commerce-service，与历史行为一致）
        tail = module.split("-")[-1]
        return f"{tail}-service"

    def schema_for(self, module: str) -> str:
        return self.module_schemas.get(module, "public")

    def auth_for(self, path: str, is_permit: bool) -> str:
        if is_permit:
            return "public"
        return "login:admin" if path.startswith(self.admin_prefix) else "login:customer"


DEFAULT_PROFILE = ScanProfile(
    module_services=_DEFAULT_MODULE_SERVICES,
    module_schemas=_DEFAULT_MODULE_SCHEMAS,
)


def from_repo(repo: dict[str, Any] | None) -> ScanProfile:
    """从仓库记录构造画像：repo.scanProfile 覆盖默认值。"""
    raw = (repo or {}).get("scanProfile")
    if not isinstance(raw, dict):
        raw = {}
    return ScanProfile(
        database=str(raw.get("database") or "shang_mall"),
        module_services={**_DEFAULT_MODULE_SERVICES,
                         **{str(k): str(v) for k, v in (raw.get("moduleServices") or {}).items()}},
        module_schemas={**_DEFAULT_MODULE_SCHEMAS,
                        **{str(k): str(v) for k, v in (raw.get("moduleSchemas") or {}).items()}},
        admin_prefix=str(raw.get("adminPrefix") or "/admin/"),
        resource_cn={str(k): str(v) for k, v in (raw.get("resourceCn") or {}).items()},
        page_aliases={str(k): [str(x) for x in v]
                      for k, v in (raw.get("pageAliases") or {}).items()
                      if isinstance(v, list)},
    )


def validate_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """API 入参校验：白名单键 + 基本形态检查，返回清洗后的 profile dict。"""
    import re

    unknown = set(raw) - set(PROFILE_KEYS)
    if unknown:
        raise ValueError(f"未知配置键：{','.join(sorted(unknown))}（允许：{','.join(PROFILE_KEYS)}")
    out: dict[str, Any] = {}
    if "database" in raw:
        db = str(raw["database"]).strip()
        if not re.fullmatch(r"[a-zA-Z_][\w]{0,59}", db):
            raise ValueError("database 必须是合法标识符（字母/下划线开头，≤60 字符）")
        out["database"] = db
    if "adminPrefix" in raw:
        prefix = str(raw["adminPrefix"]).strip()
        if not prefix.startswith("/") or len(prefix) > 60:
            raise ValueError("adminPrefix 必须以 / 开头（≤60 字符）")
        out["adminPrefix"] = prefix
    for key in ("moduleServices", "moduleSchemas", "resourceCn"):
        if key in raw:
            value = raw[key]
            if not isinstance(value, dict) or len(value) > 200:
                raise ValueError(f"{key} 必须是对象（≤200 条）")
            out[key] = {str(k)[:60]: str(v)[:60] for k, v in value.items()}
    if "pageAliases" in raw:
        value = raw["pageAliases"]
        if not isinstance(value, dict) or len(value) > 200:
            raise ValueError("pageAliases 必须是对象（≤200 条）")
        out["pageAliases"] = {str(k)[:60]: [str(x)[:60] for x in v][:10]
                              for k, v in value.items() if isinstance(v, list)}
    return out
