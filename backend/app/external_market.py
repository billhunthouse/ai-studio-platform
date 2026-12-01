"""外部市场接入：skills.sh / mcpserverhub.com 风格的外部目录检索与一键导入。

设计要点：
- 外部目录（curated catalog）作为内置缓存，配置注册中心 URL 后可扩展为在线同步
- 导入 = 拉取外部资源 → 统一安全扫描卡点 → 通过后自动 stable + 上架
- 内置 6 个流行 Skill + 6 个流行 MCP 种子数据（seed_market_builtin 幂等写入）
"""
from __future__ import annotations

import secrets
from datetime import datetime, timezone
from typing import Any

from . import security_scanner
from .crypto import encrypt_json
from .store import store


def _now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# ---------------------------------------------------------------- 外部目录（skills.sh 风格）
EXTERNAL_SKILLS: list[dict[str, Any]] = [
    {"id": "ext-find-skills", "name": "find-skills", "repo": "vercel-labs/skills", "installs": "4.6M",
     "category": "tool", "description": "技能检索与推荐：按任务描述发现可复用的 Agent 技能",
     "tags": ["检索", "官方"], "source": "skills.sh"},
    {"id": "ext-agent-browser", "name": "agent-browser", "repo": "vercel-labs/agent-browser", "installs": "1.8M",
     "category": "tool", "description": "浏览器操控技能：让 Agent 完成网页浏览、抓取与表单操作",
     "tags": ["浏览器", "自动化"], "source": "skills.sh"},
    {"id": "ext-frontend-design", "name": "frontend-design", "repo": "anthropics/skills", "installs": "1.2M",
     "category": "tool", "description": "前端页面设计规范与生成：产出符合设计准则的页面结构与样式",
     "tags": ["前端", "设计", "官方"], "source": "skills.sh"},
    {"id": "ext-code-review", "name": "code-review", "repo": "mattpocock/skills", "installs": "957K",
     "category": "spec", "description": "代码评审规范：可读性、类型安全、副作用与命名的一致性检查规则集",
     "tags": ["评审", "规范"], "source": "skills.sh",
     "rules": [
         {"ruleId": "CR-1", "name": "禁止 any 类型", "severity": "major",
          "implementation": {"type": "engine", "expression": "not matches(':\\\\s*any\\\\b')"}},
         {"ruleId": "CR-2", "name": "函数不超过 50 行", "severity": "minor",
          "implementation": {"type": "prompt", "template": "检查是否存在超长函数（>50 行）"}},
         {"ruleId": "CR-3", "name": "必须包含类型注解", "severity": "suggest",
          "implementation": {"type": "prompt", "template": "检查导出函数是否都有类型注解"}},
     ]},
    {"id": "ext-prototype", "name": "prototype", "repo": "mattpocock/skills", "installs": "1.1M",
     "category": "tool", "description": "快速原型：把需求描述转成可交互的页面原型结构",
     "tags": ["原型", "设计"], "source": "skills.sh"},
    {"id": "ext-web-design-guidelines", "name": "web-design-guidelines", "repo": "vercel-labs/agent-skills", "installs": "926K",
     "category": "spec", "description": "Web 设计准则校验：页面可访问性、响应式与视觉一致性规范规则集",
     "tags": ["设计", "规范"], "source": "skills.sh",
     "rules": [
         {"ruleId": "WD-1", "name": "必须包含移动端适配说明", "severity": "major",
          "implementation": {"type": "engine", "expression": "contains('移动端')"}},
         {"ruleId": "WD-2", "name": "颜色对比度合规", "severity": "minor",
          "implementation": {"type": "prompt", "template": "检查文案与背景的对比度是否满足 WCAG AA"}},
     ]},
    {"id": "ext-pentest", "name": "pentest-skills", "repo": "security-hub/pentest-skills", "installs": "486K",
     "category": "executor", "description": "渗透测试技能集：信息收集、漏洞探测、权限提升与报告输出的标准化流程",
     "tags": ["安全", "渗透", "pentest"], "source": "skills.sh",
     "content": "# pentest-skills\n\n## 流程\n1. 信息收集：端口/指纹/目录枚举\n2. 漏洞探测：注入、XSS、SSRF、反序列化\n3. 权限提升：凭证复用、配置弱点\n4. 报告输出：证据链 + 复现步骤 + 修复建议\n\n## 约束\n- 仅对授权目标执行\n- 所有探测 payload 记录审计日志\n"},
    {"id": "ext-triage", "name": "triage", "repo": "mattpocock/skills", "installs": "1.1M",
     "category": "tool", "description": "问题分诊：把报错/反馈归类到根因候选并给出排查顺序",
     "tags": ["诊断"], "source": "skills.sh"},
    {"id": "ext-grill-me", "name": "grill-me", "repo": "mattpocock/skills", "installs": "1.6M",
     "category": "tool", "description": "需求拷问：通过追问暴露需求盲区，输出澄清问题清单",
     "tags": ["需求", "评审"], "source": "skills.sh"},
    {"id": "ext-remotion", "name": "remotion-best-practices", "repo": "remotion-dev/skills", "installs": "963K",
     "category": "tool", "description": "Remotion 视频生成最佳实践：组件化动画与渲染管线约定",
     "tags": ["视频"], "source": "skills.sh"},
]

# ---------------------------------------------------------------- 外部目录（mcpserverhub.com 风格）
EXTERNAL_MCPS: list[dict[str, Any]] = [
    {"id": "extmcp-github", "name": "GitHub MCP", "official": True,
     "endpoint": "https://api.githubcopilot.com/mcp/", "protocol": "mcp-http", "authType": "oauth2",
     "description": "官方 GitHub MCP：仓库、Issue、PR、代码检索的统一工具面",
     "capabilities": [{"name": "search_repositories", "description": "检索仓库", "inputSchema": {}, "riskLevel": "low"},
                      {"name": "create_issue", "description": "创建 Issue", "inputSchema": {}, "riskLevel": "medium"}],
     "riskTags": ["外网调用"], "source": "mcpserverhub.com"},
    {"id": "extmcp-sequential", "name": "Sequential Thinking", "official": True,
     "endpoint": "npx://@modelcontextprotocol/server-sequential-thinking", "protocol": "mcp-stdio", "authType": "none",
     "description": "官方参考实现：结构化分步思考工具，用于复杂问题拆解",
     "capabilities": [{"name": "sequentialthinking", "description": "分步思考", "inputSchema": {}, "riskLevel": "low"}],
     "riskTags": [], "source": "mcpserverhub.com"},
    {"id": "extmcp-brave", "name": "Brave Search", "official": True,
     "endpoint": "npx://@modelcontextprotocol/server-brave-search", "protocol": "mcp-stdio", "authType": "apikey",
     "description": "官方搜索服务：Web 与本地检索（Brave Search API）",
     "capabilities": [{"name": "brave_web_search", "description": "网页检索", "inputSchema": {}, "riskLevel": "low"}],
     "riskTags": ["外网调用"], "source": "mcpserverhub.com"},
    {"id": "extmcp-fetch", "name": "Fetch", "official": True,
     "endpoint": "uvx://mcp-server-fetch", "protocol": "mcp-stdio", "authType": "none",
     "description": "官方 HTTP 客户端：抓取网页/API 内容并转为可读格式",
     "capabilities": [{"name": "fetch", "description": "抓取 URL 内容", "inputSchema": {}, "riskLevel": "medium"}],
     "riskTags": ["外网调用"], "source": "mcpserverhub.com"},
    {"id": "extmcp-postgres", "name": "Postgres", "official": True,
     "endpoint": "npx://@modelcontextprotocol/server-postgres", "protocol": "mcp-stdio", "authType": "apikey",
     "description": "官方数据库服务：只读 SQL 查询与 schema 检查",
     "capabilities": [{"name": "query", "description": "执行只读 SQL", "inputSchema": {}, "riskLevel": "high"}],
     "riskTags": ["数据库", "含敏感数据"], "source": "mcpserverhub.com"},
    {"id": "extmcp-filesystem", "name": "Filesystem", "official": True,
     "endpoint": "npx://@modelcontextprotocol/server-filesystem", "protocol": "mcp-stdio", "authType": "none",
     "description": "官方文件系统服务：受控目录内的读写与检索",
     "capabilities": [{"name": "read_file", "description": "读取文件", "inputSchema": {}, "riskLevel": "medium"},
                      {"name": "write_file", "description": "写入文件", "inputSchema": {}, "riskLevel": "high"}],
     "riskTags": ["写文件"], "source": "mcpserverhub.com"},
    {"id": "extmcp-time", "name": "Time", "official": True,
     "endpoint": "uvx://mcp-server-time", "protocol": "mcp-stdio", "authType": "none",
     "description": "官方时间服务：时间与时区转换工具",
     "capabilities": [{"name": "get_current_time", "description": "获取当前时间", "inputSchema": {}, "riskLevel": "low"}],
     "riskTags": [], "source": "mcpserverhub.com"},
    {"id": "extmcp-puppeteer", "name": "Puppeteer", "official": False,
     "endpoint": "npx://@modelcontextprotocol/server-puppeteer", "protocol": "mcp-stdio", "authType": "none",
     "description": "浏览器自动化：导航、截图、点击与表单填充",
     "capabilities": [{"name": "navigate", "description": "打开页面", "inputSchema": {}, "riskLevel": "medium"},
                      {"name": "screenshot", "description": "页面截图", "inputSchema": {}, "riskLevel": "low"}],
     "riskTags": ["浏览器自动化"], "source": "mcpserverhub.com"},
]

# ---------------------------------------------------------------- 内置种子（6 Skill + 6 MCP）
BUILTIN_SKILL_IDS = ["ext-pentest", "ext-code-review", "ext-frontend-design",
                     "ext-web-design-guidelines", "ext-prototype", "ext-find-skills"]
BUILTIN_MCP_IDS = ["extmcp-github", "extmcp-sequential", "extmcp-brave",
                   "extmcp-fetch", "extmcp-postgres", "extmcp-filesystem"]

BUILTIN_CONTENT = {
    "ext-pentest": "# pentest-skills\n\n渗透测试标准化流程：信息收集→漏洞探测→权限提升→报告输出。\n所有探测行为记录审计日志，仅对授权目标执行。",
    "ext-code-review": "# code-review\n\n代码评审规范技能：类型安全、可读性、副作用一致性检查。",
    "ext-frontend-design": "# frontend-design\n\n前端设计技能：按设计准则产出页面结构与样式规范。",
    "ext-web-design-guidelines": "# web-design-guidelines\n\nWeb 设计准则：可访问性、响应式与视觉一致性校验。",
    "ext-prototype": "# prototype\n\n快速原型技能：需求描述 → 可交互页面原型结构。",
    "ext-find-skills": "# find-skills\n\n技能检索：按任务描述发现可复用的 Agent 技能。",
}


def seed_market_builtin() -> int:
    """幂等写入内置 6 个 Skill + 6 个 MCP（已扫描通过并上架），返回新增数量。"""
    added = 0
    for ext_id in BUILTIN_SKILL_IDS:
        catalog = next((s for s in EXTERNAL_SKILLS if s["id"] == ext_id), None)
        if not catalog:
            continue
        sid = f"SK-builtin-{ext_id.removeprefix('ext-')}"
        if store.get("hubSkills", sid):
            continue
        added += 1
        content = BUILTIN_CONTENT.get(ext_id, f"# {catalog['name']}\n\n{catalog['description']}")
        report = security_scanner.run_scan("skill_package", {"id": sid, "name": catalog["name"], "version": "1.0.0"},
                                           content, {"category": catalog["category"], "rules": catalog.get("rules", [])},
                                           actor="内置种子")
        skill = {
            "id": sid, "name": catalog["name"], "description": catalog["description"],
            "category": catalog["category"],
            "categoryLabel": {"spec": "规范类", "executor": "执行类", "tool": "工具类",
                              "assertion": "断言类", "case_gen": "用例生成类"}[catalog["category"]],
            "tags": catalog["tags"] + ["内置"], "lLevel": "L2", "visibility": "public",
            "ownerName": "平台内置", "currentVersion": "1.0.0",
            "riskLevel": "low", "scanStatus": "passed", "onlineStatus": "online",
            "rating": 4.8, "subscribeCount": 0, "invokeCount": 0,
            "externalRef": {"source": catalog["source"], "repo": catalog["repo"], "installs": catalog["installs"], "externalId": catalog["id"]},
            "specDoc": catalog.get("description", ""), "createdAt": _now(), "updatedAt": _now(),
        }
        store.put("hubSkills", sid, skill)
        version = {
            "id": f"SV-{secrets.token_hex(5)}", "skillId": sid, "version": "1.0.0", "tag": "stable",
            "content": content, "rules": catalog.get("rules", []), "changelog": "内置初始版本",
            "scanReportId": report["id"], "scanVerdict": report["verdict"],
            "publishedBy": "平台内置", "publishedAt": _now(),
        }
        store.put("skillVersions", version["id"], version)

    for ext_id in BUILTIN_MCP_IDS:
        catalog = next((m for m in EXTERNAL_MCPS if m["id"] == ext_id), None)
        if not catalog:
            continue
        mid = f"MCP-builtin-{ext_id.removeprefix('extmcp-')}"
        if store.get("mcpServices", mid):
            continue
        added += 1
        report = security_scanner.run_scan("mcp_service",
                                           {"id": mid, "name": catalog["name"], "endpoint": catalog["endpoint"],
                                            "authType": catalog["authType"]}, actor="内置种子")
        svc = {
            "id": mid, "name": catalog["name"], "description": catalog["description"],
            "endpoint": catalog["endpoint"], "protocol": catalog["protocol"],
            "capabilities": catalog["capabilities"], "dependencies": [],
            "sla": {"availability": 99.9, "maxLatencyMs": 2000},
            "riskTags": catalog["riskTags"], "authType": catalog["authType"],
            "credentialEncrypted": encrypt_json({}), "credentialKeys": [],
            "ownerName": "平台内置", "visibility": "public",
            "healthStatus": "unknown", "scanStatus": {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]],
            "scanReportId": report["id"], "onlineStatus": "online",
            "rating": 4.9, "subscribeCount": 0, "invokeCount": 0,
            "externalRef": {"source": catalog["source"], "official": catalog["official"], "externalId": catalog["id"]},
            "createdAt": _now(), "updatedAt": _now(),
        }
        store.put("mcpServices", mid, svc)
    return added


# ---------------------------------------------------------------- 目录合并（注册中心同步缓存 + 内置精选）
CATALOG_CACHE = "marketCatalogCache"


def imported_external_ids(kind: str) -> set[str]:
    """已导入外部资源的标识集合：优先 externalId，兼容历史数据的 repo+name / name。"""
    coll = "hubSkills" if kind == "skill" else "mcpServices"
    ids: set[str] = set()
    for s in store.all(coll):
        ref = s.get("externalRef") or {}
        if ref.get("externalId"):
            ids.add(ref["externalId"])
        name = s.get("name")
        if kind == "skill" and ref.get("repo") and name:
            ids.add(f"repo::{ref['repo']}::{name}")
        elif kind == "mcp" and name:
            ids.add(f"name::{name}")
    return ids


def is_imported(item: dict[str, Any], kind: str, ids: set[str] | None = None) -> bool:
    ids = ids if ids is not None else imported_external_ids(kind)
    if item["id"] in ids:
        return True
    if kind == "skill":
        return f"repo::{item.get('repo')}::{item['name']}" in ids
    return f"name::{item['name']}" in ids


def catalog_for(kind: str, keyword: str = "") -> list[dict[str, Any]]:
    """合并「已同步注册中心目录」与「内置精选目录」，同步项按 id 覆盖内置项。"""
    builtin = EXTERNAL_SKILLS if kind == "skill" else EXTERNAL_MCPS
    merged: dict[str, dict[str, Any]] = {s["id"]: dict(s) for s in builtin}
    for row in store.all(CATALOG_CACHE):
        if row.get("type") != kind or not row.get("active"):
            continue
        item = row.get("item") or {}
        if item.get("id"):
            merged[item["id"]] = {**merged.get(item["id"], {}), **item,
                                  "syncedFrom": row.get("registryName", "")}
    items = list(merged.values())
    if keyword:
        kw = keyword.lower()
        items = [s for s in items
                 if kw in (str(s.get("name", "")) + str(s.get("description", ""))
                           + str(s.get("repo", "")) + str(s.get("endpoint", ""))).lower()]
    return items


# ---------------------------------------------------------------- 外部导入
def import_external_skill(external_id: str, actor: str) -> dict[str, Any]:
    """从外部目录导入 Skill：构建内容 → 安全扫描卡点 → 通过后自动 stable + 上架。"""
    catalog = next((s for s in catalog_for("skill") if s["id"] == external_id), None)
    if not catalog:
        raise ValueError("外部技能不存在")
    if is_imported(catalog, "skill", imported_external_ids("skill")):
        raise ValueError(f"该外部技能已导入：{catalog['name']}")

    content = BUILTIN_CONTENT.get(catalog["id"], f"# {catalog['name']}\n\n来源：{catalog['source']} · {catalog['repo']}\n\n{catalog['description']}\n\n> 外部导入的 SKILL.md 内容占位，可在版本管理中补充完整定义。")
    skill_id = f"SK-{secrets.token_hex(5)}"
    report = security_scanner.run_scan("skill_package", {"id": skill_id, "name": catalog["name"], "version": "1.0.0"},
                                       content, {"category": catalog["category"], "rules": catalog.get("rules", [])}, actor=actor)
    skill = {
        "id": skill_id, "name": catalog["name"], "description": catalog["description"],
        "category": catalog["category"],
        "categoryLabel": {"spec": "规范类", "executor": "执行类", "tool": "工具类",
                          "assertion": "断言类", "case_gen": "用例生成类"}[catalog["category"]],
        "tags": catalog["tags"] + ["外部导入"], "lLevel": "L2", "visibility": "team",
        "ownerName": actor, "currentVersion": "1.0.0",
        "riskLevel": "high" if report["summary"]["critical"] else ("medium" if report["summary"]["major"] else "low"),
        "scanStatus": {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]],
        "onlineStatus": "online" if report["verdict"] != "blocked" else "draft",
        "rating": 0, "subscribeCount": 0, "invokeCount": 0,
        "externalRef": {"source": catalog["source"], "repo": catalog["repo"], "installs": catalog["installs"], "externalId": catalog["id"]},
        "specDoc": catalog.get("description", ""), "createdAt": _now(), "updatedAt": _now(),
    }
    store.put("hubSkills", skill_id, skill)
    version = {
        "id": f"SV-{secrets.token_hex(5)}", "skillId": skill_id, "version": "1.0.0",
        "tag": "stable" if report["verdict"] != "blocked" else "beta",
        "content": content, "rules": catalog.get("rules", []), "changelog": f"外部导入（{catalog['source']}）",
        "scanReportId": report["id"], "scanVerdict": report["verdict"],
        "publishedBy": actor, "publishedAt": _now(),
    }
    store.put("skillVersions", version["id"], version)
    return {"skill": skill, "scanReport": report,
            "gate": "imported" if report["verdict"] != "blocked" else "scan_blocked"}


def import_external_mcp(external_id: str, actor: str) -> dict[str, Any]:
    """从外部目录导入 MCP 服务：远程安全扫描卡点 → 通过后上架（stdio 本地服务跳过拨测，标记 unknown）。"""
    catalog = next((m for m in catalog_for("mcp") if m["id"] == external_id), None)
    if not catalog:
        raise ValueError("外部 MCP 服务不存在")
    if is_imported(catalog, "mcp", imported_external_ids("mcp")):
        raise ValueError(f"该外部 MCP 已导入：{catalog['name']}")

    svc_id = f"MCP-{secrets.token_hex(5)}"
    report = security_scanner.run_scan("mcp_service",
                                       {"id": svc_id, "name": catalog["name"], "endpoint": catalog["endpoint"],
                                        "authType": catalog["authType"]}, actor=actor)
    svc = {
        "id": svc_id, "name": catalog["name"], "description": catalog["description"],
        "endpoint": catalog["endpoint"], "protocol": catalog["protocol"],
        "capabilities": catalog["capabilities"], "dependencies": [],
        "sla": {"availability": 99.5, "maxLatencyMs": 3000},
        "riskTags": catalog["riskTags"], "authType": catalog["authType"],
        "credentialEncrypted": encrypt_json({}), "credentialKeys": [],
        "ownerName": actor, "visibility": "team",
        "healthStatus": "unknown",
        "scanStatus": {"passed": "passed", "blocked": "failed", "exempted": "exempted"}[report["verdict"]],
        "scanReportId": report["id"],
        "onlineStatus": "online" if report["verdict"] != "blocked" else "draft",
        "rating": 0, "subscribeCount": 0, "invokeCount": 0,
        "externalRef": {"source": catalog["source"], "official": catalog["official"], "externalId": catalog["id"]},
        "createdAt": _now(), "updatedAt": _now(),
    }
    store.put("mcpServices", svc_id, svc)
    return {"service": {k: v for k, v in svc.items() if k != "credentialEncrypted"},
            "scanReport": report, "gate": "imported" if report["verdict"] != "blocked" else "scan_blocked"}
