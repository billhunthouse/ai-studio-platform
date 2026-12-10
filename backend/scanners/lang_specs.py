"""语言知识 spec 表（P1 · CBM 的 CBMLangSpec 思路）。

把散落在提取器里的语言/框架知识（哪些注解是路由、实体怎么标注、
哪些参数是框架注入）从代码里抽成声明式表：
- 提取器（java_ast 等）只写通用 AST 遍历逻辑，按 spec 取知识；
- 调整框架适配 = 改表；新增语言 = 加一条 spec + 一个提取器模块。

边界：spec 描述"语言知识"，仓库级差异（模块→服务映射、资源中文词典）
属于 scan_profile（P1 去硬编码），不进这张表。
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LangSpec:
    key: str
    # ---- Controller / 路由提取 ----
    """映射注解 → HTTP 动词（如 GetMapping→GET）"""
    mapping_annotations: dict[str, str] = field(default_factory=dict)
    """类级路由前缀注解（如 RequestMapping）"""
    class_prefix_annotation: str = ""
    """接口文档注解（取 summary/description，如 Swagger 的 Operation）"""
    operation_annotation: str = ""
    # ---- 实体 / 表提取 ----
    """实体注解（如 MyBatis-Plus 的 TableName）"""
    entity_annotation: str = ""
    """基类名（继承时补基类列）"""
    base_entity: str = ""
    base_columns: tuple[dict, ...] = ()
    """字段排除注解 + 判定片段（如 TableField 的 exist = false）"""
    field_skip_annotation: str = ""
    field_skip_pattern: str = ""
    """主键注解（如 TableId）"""
    id_annotation: str = ""
    """字段注释注解 + 属性名（如 Schema 的 description）"""
    comment_annotation: str = ""
    comment_attr: str = ""
    # ---- 关联约定 ----
    service_suffix: str = "Service"
    mapper_suffix: str = "Mapper"
    """框架注入的参数类型（不是接口契约的一部分）"""
    injected_param_types: tuple[str, ...] = ()


JAVA = LangSpec(
    key="java",
    mapping_annotations={
        "GetMapping": "GET", "PostMapping": "POST", "PutMapping": "PUT",
        "DeleteMapping": "DELETE", "PatchMapping": "PATCH",
    },
    class_prefix_annotation="RequestMapping",
    operation_annotation="Operation",
    entity_annotation="TableName",
    base_entity="BaseEntity",
    base_columns=(
        {"name": "id", "type": "bigint", "nullable": False, "primaryKey": True,
         "comment": "主键（雪花 ID）"},
        {"name": "created_at", "type": "timestamptz", "nullable": True,
         "primaryKey": False, "comment": "创建时间"},
        {"name": "updated_at", "type": "timestamptz", "nullable": True,
         "primaryKey": False, "comment": "更新时间"},
        {"name": "deleted", "type": "bool", "nullable": True,
         "primaryKey": False, "comment": "逻辑删除标记"},
        {"name": "trace_id", "type": "varchar(255)", "nullable": True,
         "primaryKey": False, "comment": "链路追踪 ID"},
    ),
    field_skip_annotation="TableField",
    field_skip_pattern=r"exist\s*=\s*false",
    id_annotation="TableId",
    comment_annotation="Schema",
    comment_attr="description",
    service_suffix="Service",
    mapper_suffix="Mapper",
    injected_param_types=(
        "HttpServletRequest", "HttpServletResponse", "HttpSession",
        "Authentication", "Principal", "BindingResult", "Model",
    ),
)

SPECS: dict[str, LangSpec] = {s.key: s for s in (JAVA,)}


def spec_for(key: str) -> LangSpec | None:
    return SPECS.get(key)
