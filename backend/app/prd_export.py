"""PRD 导出为 Markdown（需求文档规范 v2 模板）。

按 v2 schema 的 21 个章节固定顺序渲染；未生成的章节输出占位，保证模板完整可比。
供 GET /prd/{requirement_id}/export.md 使用，也可离线调用。
"""
from __future__ import annotations

from typing import Any

# 章节顺序与《需求文档规范》/ prd_rewrite.build 的 v2 schema 对齐
SECTION_ORDER = [
    "docInfo", "overview", "scope", "roles", "glossary", "userStories",
    "features", "flows", "businessRules", "acceptance", "nfr",
    "dataDictionary", "exceptions", "dependencies", "openIssues",
    "apis", "dataModel", "coverage", "traceability", "quality", "codeEvidence",
]

_TITLES = {
    "docInfo": "文档信息", "overview": "需求概述", "scope": "范围",
    "roles": "角色与权限", "glossary": "术语表", "userStories": "用户故事",
    "features": "功能规格", "flows": "业务流程与状态机", "businessRules": "业务规则",
    "acceptance": "验收标准（GWT）", "nfr": "非功能需求", "dataDictionary": "数据字典",
    "exceptions": "异常与边界", "dependencies": "依赖与假设", "openIssues": "遗留与待定",
    "apis": "接口清单", "dataModel": "数据模型", "coverage": "覆盖与缺口",
    "traceability": "追溯矩阵", "quality": "质量门禁", "codeEvidence": "代码证据",
}

_PLACEHOLDER = "（本章未生成）"


def _esc(v: Any) -> str:
    return str(v if v is not None else "").replace("|", "\\|").replace("\n", " ")


def _table(headers: list[str], rows: list[list[Any]]) -> list[str]:
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join(["---"] * len(headers)) + "|"]
    for r in rows:
        out.append("| " + " | ".join(_esc(c) for c in r) + " |")
    return out


def _kv_lines(d: dict[str, Any], keys: list[tuple[str, str]]) -> list[str]:
    return [f"- **{label}：** {_esc(d.get(k))}" for k, label in keys if d.get(k) not in (None, "", [])]


def _render(name: str, s: dict[str, Any], doc: dict[str, Any]) -> list[str]:
    lines: list[str] = []

    if name == "docInfo":
        d = s.get("docInfo") or {}
        lines += _kv_lines(d, [("docId", "文档编号"), ("version", "版本"), ("previousVersion", "上一版本"),
                               ("author", "作者"), ("status", "状态"), ("source", "来源"), ("domain", "业务域")])
        if d.get("reviewers"):
            lines.append("- **评审人：** " + "、".join(_esc(x) for x in d["reviewers"]))
        for c in d.get("changeLog") or []:
            lines.append(f"- 变更 {c.get('version', '')}（{c.get('at', '')} {c.get('author', '')}）：{c.get('summary', '')}")

    elif name == "overview":
        d = s.get("overview") or {}
        lines += _kv_lines(d, [("title", "名称"), ("background", "背景"), ("goal", "目标"),
                               ("problem", "问题"), ("businessValue", "业务价值"),
                               ("consequence", "不做的后果"), ("priority", "优先级"),
                               ("owner", "负责人"), ("version", "需求版本")])

    elif name == "scope":
        d = s.get("scope") or {}
        for key, label in (("inScope", "范围内"), ("outOfScope", "范围外"), ("assumptions", "假设")):
            items = d.get(key) or []
            if items:
                lines.append(f"**{label}**")
                lines += [f"- {_esc(x)}" for x in items]

    elif name == "roles":
        rows = [[r.get("role"), r.get("entry"), "、".join(r.get("operations") or []), r.get("dataScope")]
                for r in s.get("roles") or []]
        if rows:
            lines += _table(["角色", "入口", "操作", "数据范围"], rows)

    elif name == "glossary":
        rows = [[g.get("term"), g.get("definition"), "、".join(g.get("aliases") or []),
                 "、".join(g.get("forbidden") or [])] for g in s.get("glossary") or []]
        if rows:
            lines += _table(["术语", "定义", "别名", "禁用说法"], rows)

    elif name == "userStories":
        for u in s.get("userStories") or []:
            story = u.get("as_json") or (
                f"作为{u.get('role', '')}，我希望{u.get('want', '')}，以便{u.get('benefit', '')}"
            )
            lines.append(f"- {story}")

    elif name == "features":
        for f in s.get("features") or []:
            lines.append(f"### {f.get('id', '')} {f.get('name', '')}")
            lines += _kv_lines(f, [("behavior", "行为"), ("precondition", "前置"), ("trigger", "触发"),
                                   ("postcondition", "后置"), ("kind", "类型")])
            if f.get("rules"):
                lines.append("- 规则：" + "；".join(_esc(r) for r in f["rules"]))
            if f.get("relatedApis"):
                lines.append("- 关联接口：" + "、".join(f"`{_esc(a)}`" for a in f["relatedApis"]))
            if f.get("relatedData"):
                lines.append("- 关联数据：" + "、".join(_esc(t) for t in f["relatedData"]))
            if f.get("exceptions"):
                lines.append("- 异常：" + "；".join(_esc(e) for e in f["exceptions"]))

    elif name == "flows":
        for step in s.get("flows") or []:
            lines.append(f"- {_esc(step)}")
        sm = s.get("stateMachine") or []
        if sm:
            lines.append("**状态机**")
            lines += _table(["从", "事件", "到", "角色", "副作用", "非法"],
                            [[m.get("from"), m.get("event"), m.get("to"), m.get("actor"),
                              m.get("effect"), "是" if m.get("illegal") else ""] for m in sm])

    elif name == "businessRules":
        for r in s.get("businessRules") or []:
            ev = f"〔{r.get('evidence')}〕" if r.get("evidence") else ""
            lines.append(f"- {r.get('text', '')}{ev}")

    elif name == "acceptance":
        for a in s.get("acceptance") or []:
            lines.append(f"### {a.get('id', '')}（{a.get('frId', '')} · {a.get('type', '')}）")
            lines.append(f"- **Given** {a.get('given', '')}")
            lines.append(f"- **When** {a.get('when', '')}")
            for t in a.get("then") or []:
                lines.append(f"- **Then** {t}")
            if a.get("anchors"):
                lines.append("- 锚点：" + "、".join(_esc(x) for x in a["anchors"]))

    elif name == "nfr":
        rows = [[n.get("category"), n.get("metric"), n.get("target"), n.get("measure")]
                for n in s.get("nfr") or []]
        if rows:
            lines += _table(["类别", "指标", "目标", "测量方法"], rows)

    elif name == "dataDictionary":
        dd = s.get("dataDictionary") or {}
        for t in dd.get("tables") or []:
            lines.append(f"### {t.get('table', '')}（主键 {t.get('primaryKey', '')}）")
            lines += _table(["字段", "类型", "必填", "取值/范围", "默认", "唯一", "脱敏", "说明"],
                            [[f.get("name"), f.get("type"),
                              "是" if f.get("required") else "", f.get("range"), f.get("default"),
                              "是" if f.get("unique") else "", "是" if f.get("masked") else "",
                              f.get("note")] for f in t.get("fields") or []])
        for inv in dd.get("invariants") or []:
            lines.append(f"- 不变量：{_esc(inv)}")

    elif name == "exceptions":
        rows = [[e.get("id"), e.get("category"), e.get("scenario"), e.get("feedback"),
                 e.get("rollback"), "是" if e.get("retryable") else "否",
                 "已覆盖" if e.get("covered") else "未覆盖"] for e in s.get("exceptions") or []]
        if rows:
            lines += _table(["编号", "类别", "场景", "反馈", "回滚", "可重试", "用例"], rows)

    elif name == "dependencies":
        rows = [[d.get("name"), d.get("type"), d.get("assumption"), d.get("fallback")]
                for d in s.get("dependencies") or []]
        if rows:
            lines += _table(["依赖", "类型", "假设", "降级方案"], rows)

    elif name == "openIssues":
        rows = [[o.get("severity"), o.get("issue"), o.get("owner"), o.get("deadline")]
                for o in s.get("openIssues") or []]
        if rows:
            lines += _table(["严重度", "事项", "负责人", "期限"], rows)

    elif name == "apis":
        for a in s.get("apis") or []:
            lines.append(f"### `{a.get('method', '')} {a.get('path', '')}` {a.get('summary', '')}")
            lines += _kv_lines(a, [("auth", "鉴权"), ("service", "服务"), ("specRef", "契约引用")])
            if a.get("params"):
                lines += _table(["参数", "位置", "类型", "必填"],
                                [[p.get("name"), p.get("in"), p.get("type"),
                                  "是" if p.get("required") else ""] for p in a["params"]])
            if a.get("bodyFields"):
                lines += _table(["请求体字段", "类型", "必填", "说明"],
                                [[f.get("name"), f.get("type"),
                                  "是" if f.get("required") else "", f.get("note")]
                                 for f in a["bodyFields"]])

    elif name == "dataModel":
        for t in s.get("dataModel") or []:
            lines.append(f"### {t.get('name', '')}（{t.get('database', '')}.{t.get('schema', '')}）")
            lines += _table(["字段", "类型", "可空", "说明"],
                            [[c.get("name"), c.get("type"),
                              "是" if c.get("nullable") else "", c.get("comment")]
                             for c in t.get("columns") or []])

    elif name == "coverage":
        c = s.get("coverage") or {}
        lines.append(f"- 覆盖层数：{c.get('coverageCount', 0)}/{c.get('total', 4)}")
        if c.get("coveredLayers"):
            lines.append("- 已覆盖：" + "、".join(_esc(x) for x in c["coveredLayers"]))
        if c.get("missingLayers"):
            lines.append("- 缺口：" + "、".join(_esc(x) for x in c["missingLayers"]))
        if c.get("note"):
            lines.append(f"- 说明：{c['note']}")

    elif name == "traceability":
        t = s.get("traceability") or {}
        rows = [[r.get("layer"), r.get("count"), r.get("status")]
                for r in t.get("rows") or []]
        if rows:
            lines += _table(["层", "实体数", "状态"], rows)
        lines.append(f"- 追溯覆盖率：{t.get('layerCoverage', 0)}%；用例 {t.get('caseCount', 0)} 条，"
                     f"已验证 {t.get('caseVerified', 0)} 条")

    elif name == "quality":
        q = s.get("quality") or {}
        lines.append(f"- 质量分：{q.get('score', 0)}（{q.get('grade', '')} 级，"
                     f"{q.get('passed', 0)}/{q.get('total', 12)} 项属性通过；"
                     f"门禁 {q.get('gatesPassed', 0)}/{q.get('gatesTotal', 0)}）")
        rows = [[a.get("name"), "通过" if a.get("pass") else "未过", a.get("note")]
                for a in q.get("attributes") or []]
        if rows:
            lines += _table(["质量属性", "结果", "说明"], rows)
        gates = [[g.get("rule"), "通过" if g.get("pass") else "未过", g.get("detail")]
                 for g in q.get("gates") or []]
        if gates:
            lines += _table(["门禁", "结果", "明细"], gates)

    elif name == "codeEvidence":
        rows = [[e.get("entryPoint"), e.get("filePath"), e.get("commit"), e.get("service")]
                for e in s.get("codeEvidence") or []]
        if rows:
            lines += _table(["入口方法", "文件", "Commit", "服务"], rows)

    return lines


def render_markdown(doc: dict[str, Any], requirement_id: str = "") -> str:
    """把 requirement_prd.doc（v2 schema）渲染为完整 Markdown 文档。"""
    s = doc.get("sections") or {}
    overview = s.get("overview") or {}
    title = overview.get("title") or requirement_id or "未命名需求"

    out: list[str] = [
        f"# 需求文档：{title}",
        "",
        f"> 模板：需求文档规范 v2（ISO/IEC/IEEE 29148 + GWT + INVEST）"
        f"　生成：{doc.get('generatedBy', '')}　时间：{doc.get('generatedAt', '')}",
        "",
    ]
    for index, name in enumerate(SECTION_ORDER, start=1):
        out.append(f"## {index}. {_TITLES[name]}")
        out.append("")
        # flows 章节同时渲染 stateMachine
        present = s.get(name) or (s.get("stateMachine") if name == "flows" else None)
        body = _render(name, s, doc) if present else []
        out += body or [_PLACEHOLDER]
        out.append("")
    return "\n".join(out)
