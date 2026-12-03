"""把技能市场中的 Skill 转换为 Anthropic SKILL.md 规范文本。

两条生成路径：
1. 本地智能解析（默认）：启发式解析提示词结构（问答清单 / 公式 / 编号步骤 / 输出要求 / 约束），
   按 Anthropic 官方最佳实践重排为「意图 → 触发 → 工作流 → 规则 → 边界 → 输出契约」，
   不依赖 LLM、结果可复现。
2. AI 增强（可选）：检测到真实 LLM Key 时，调用模型把提示词编译成高质量 SKILL.md；
   失败或不可用静默回退本地解析。

返回结构带 mode 字段（ai / local）标明生成方式，并保留 originalPrompt 供对照。
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from . import llm
from .config import settings

# 分类 → 使用时机（写入 description 的 when-to-use 部分）
_WHEN_TO_USE = {
    "spec": "需要校验需求、代码、用例或流程是否符合规范并输出判定结论时",
    "executor": "需要自动执行测试任务、生成测试方案或产出测试工件时",
    "tool": "需要做报文格式化、Diff 对比、加解密等无副作用辅助处理时",
    "assertion": "需要基于响应 Schema 与业务规则生成或校验断言时",
    "case_gen": "需要基于需求、接口或原型生成测试用例草稿时",
}

# 分类 → 核心用途（放 description 最前，官方要求 key use case first）
_CORE_USE = {
    "spec": "校验规范符合性并输出结构化判定",
    "executor": "执行测试任务并产出规范工件",
    "tool": "完成辅助计算与格式转换",
    "assertion": "生成与校验测试断言",
    "case_gen": "从需求生成测试用例草稿",
}

_SEVERITY_CN = {"blocker": "阻断", "major": "中危", "minor": "低危", "suggest": "建议"}
_IMPL_CN = {"engine": "规则引擎", "prompt": "AI 语义", "assertion": "断言"}

# 分类 → 通用工作流骨架（官方推荐 workflow 模式）
_WORKFLOW_SKELETON: dict[str, list[str]] = {
    "spec": [
        "明确待校验对象与目标规范版本",
        "逐条执行校验规则，记录命中位置与证据",
        "按严重度汇总结论，标出阻断项",
        "输出结构化判定与整改建议",
    ],
    "executor": [
        "确认任务目标、输入材料与完成标准",
        "按执行指令逐步推进，必要时向用户补齐缺失信息",
        "产出工件并进行自检",
        "输出最终结果及验证依据",
    ],
    "tool": [
        "读取输入并校验格式合法性",
        "执行转换/计算",
        "校验输出结构与预期一致",
        "返回处理结果",
    ],
    "assertion": [
        "解析响应 Schema 与业务规则",
        "生成覆盖状态码、字段存在性与值域的断言",
        "校验断言可执行性与误报风险",
        "输出断言清单",
    ],
    "case_gen": [
        "解析需求并提取功能点与验收标准",
        "按正向/边界/异常/安全维度展开场景",
        "去重并标注优先级",
        "输出可执行用例草稿",
    ],
}


def _yaml_str(value: str) -> str:
    v = (value or "").replace("\\", "\\\\").replace('"', '\\"')
    return f'"{v.replace(chr(13), " ").replace(chr(10), " ")}"'


def _slug(name: str, skill_id: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").strip().lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)
    if not s:
        s = re.sub(r"[^a-z0-9]+", "-", skill_id.lower()).strip("-") or "skill"
    return s[:64]


# ------------------------------------------------------------------ 本地智能解析

def _parse_prompt(content: str) -> dict[str, Any]:
    """从提示词中识别问答清单、公式、编号步骤、输出要求、约束。"""
    result: dict[str, Any] = {
        "questions": [], "formulas": [], "steps": [],
        "output_reqs": [], "constraints": [], "purposes": [], "narrative": [],
    }
    lines = [ln.rstrip() for ln in content.splitlines()]
    section = "narrative"

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        # 段落标题识别
        if re.match(r"^(用途|目的|使用场景|何时使用|输出要求|输出格式|约束|限制|注意事项|要求|规则|步骤|流程|执行步骤)\s*[:：]?\s*$", line):
            key = line.rstrip("：:")
            section = {
                "用途": "purposes", "目的": "purposes", "使用场景": "purposes",
                "输出要求": "output_reqs", "输出格式": "output_reqs", "要求": "output_reqs",
                "约束": "constraints", "限制": "constraints", "注意事项": "constraints",
                "规则": "constraints", "步骤": "steps", "流程": "steps", "执行步骤": "steps",
            }.get(key, "narrative")
            continue
        # 段落标题带冒号同行：用途：...
        m = re.match(r"^(用途|目的|输出要求|输出格式|约束|限制|规则)\s*[:：]\s*(.+)$", line)
        if m:
            target = {
                "用途": "purposes", "目的": "purposes", "输出要求": "output_reqs",
                "输出格式": "output_reqs", "约束": "constraints", "限制": "constraints", "规则": "constraints",
            }[m.group(1)]
            result[target].append(m.group(2).strip())
            continue

        # 问答清单：字母序号 a. b. c. 或中文问句结尾
        if re.match(r"^[a-zA-Z][\.、\)]\s*", line) and ("？" in line or "?" in line or "【" in line):
            result["questions"].append(re.sub(r"^[a-zA-Z][\.、\)]\s*", "", line))
            continue
        if re.match(r"^\d+[\.、\)]\s*.+[？?]", line):
            result["questions"].append(re.sub(r"^\d+[\.、\)]\s*", "", line))
            continue
        # 编号步骤：第N步 / 数字序号（非问句）
        if re.match(r"^第[一二三四五六七八九十\d]+步", line) or re.match(r"^\d+[\.、\)]\s+", line):
            if section == "steps" or not ("？" in line or "?" in line):
                result["steps"].append(line)
                continue
        # 公式：含 = 且带计算语义
        if "=" in line and re.search(r"[QPSQPS线程数系数权重峰值公式计算]|=[^=]", line):
            result["formulas"].append(line)
            continue
        # 行首「用途：」已处理；项目符号按当前段落归类
        if section == "purposes" or (line.startswith("用途") and "：" in line):
            result["purposes"].append(line.lstrip("•-*· "))
            continue
        if section == "output_reqs":
            result["output_reqs"].append(line.lstrip("•-*· "))
            continue
        if section == "constraints":
            result["constraints"].append(line.lstrip("•-*· "))
            continue
        if section == "steps":
            result["steps"].append(line.lstrip("•-*· "))
            continue
        result["narrative"].append(line)

    return result


def _extract_triggers(text: str, category: str, skill_name: str = "") -> list[str]:
    """从提示词中提取简洁触发词（2-10 字），过滤括号备注与长句。"""
    triggers: list[str] = []

    # 技能名本身是最强触发信号（去掉通用后缀）
    name_base = re.sub(r"[-_]?(skill|技能)$", "", skill_name, flags=re.IGNORECASE).replace("-", " ")
    if name_base and len(name_base) <= 20:
        triggers.append(name_base)

    # 【】内通常是示例/占位说明，只在足够短时收录
    for kw in re.findall(r"【([^】]{2,10})】", text):
        if kw not in triggers and not re.search(r"[，。、？?／/]", kw):
            triggers.append(kw)

    # 动宾短语，限制长度，排除含标点的碎片
    for m in re.finditer(r"(生成|设计|评审|校验|检查|转换|分析|编写|输出)([\u4e00-\u9fa5A-Za-z0-9]{2,8})", text):
        phrase = m.group(0)
        if phrase not in triggers and len(phrase) <= 10:
            triggers.append(phrase)
        if len(triggers) >= 6:
            break

    if not triggers:
        triggers = [_CORE_USE.get(category, "执行该技能任务")]
    return triggers[:6]


def _local_build(skill: dict[str, Any], version: dict[str, Any] | None) -> dict[str, Any]:
    category = skill.get("category", "executor")
    category_label = {"spec": "规范类", "executor": "执行类", "tool": "工具类", "assertion": "断言类", "case_gen": "用例生成类"}.get(category, category)
    raw_name = skill.get("name") or skill["id"]
    slug = _slug(raw_name, skill["id"])
    skill_id = skill["id"]
    content = ((version or {}).get("content") or "").strip()
    rules: list[dict[str, Any]] = (version or {}).get("rules") or []
    parsed = _parse_prompt(content)
    triggers = _extract_triggers(content, category, raw_name)

    core = _CORE_USE.get(category, "执行对应测试任务")
    when = _WHEN_TO_USE.get(category, "需要复用该技能完成对应任务时")
    # description 核心用途前置（官方要求 key use case first）；技能名作为主触发信号
    description = f"{core}（{raw_name}）。{when}。"

    version_no = (version or {}).get("version") or skill.get("currentVersion") or "0.1.0"
    tag = (version or {}).get("tag") or "beta"
    l_level = skill.get("lLevel", "L1")
    visibility = skill.get("visibility", "team")

    lines: list[str] = [
        "---",
        f"name: {_yaml_str(slug)}",
        f"description: {_yaml_str(description[:1024])}",
        "---",
        "",
        f"# {raw_name}",
        "",
        f"> **意图**：{core}。本技能面向 {category_label}场景，自主等级 {l_level}。",
        "",
        "## 何时使用",
        f"当用户请求命中以下任一信号时加载本技能：{('、'.join(triggers))}。{when}。",
        "",
        "## 输入",
    ]

    # 输入：问答清单（把原文问句转成需收集的参数）
    if parsed["questions"]:
        lines.append("执行前需确认以下信息（缺失时逐项向用户提问，不要臆测）：")
        lines.append("")
        for q in parsed["questions"]:
            q_clean = re.sub(r"\s*【[^】]*】\s*", "", q).strip()
            lines.append(f"- {q_clean}")
    elif parsed["narrative"]:
        lines.append("来自调用方的任务描述与背景材料：")
        lines.append("")
        for n in parsed["narrative"][:8]:
            lines.append(f"- {n}")
    else:
        lines.append("- 任务描述与目标产物说明")
    lines.append("")

    # 工作流：骨架 + 原文编号步骤融合
    lines += ["## 工作流", ""]
    skeleton = _WORKFLOW_SKELETON.get(category, _WORKFLOW_SKELETON["executor"])
    steps = parsed["steps"] or skeleton
    for i, st in enumerate(steps, 1):
        cleaned = re.sub(r"^第[一二三四五六七八九十\d]+步\s*[:：]?\s*", "", st)
        cleaned = re.sub(r"^\d+[\.、\)]\s*", "", cleaned)
        lines.append(f"{i}. {cleaned}")
    lines.append("")

    # 领域规则：公式原文保留
    if parsed["formulas"]:
        lines += ["## 领域规则与公式", "严格按以下公式计算，不得凭经验估算：", ""]
        for f in parsed["formulas"]:
            lines.append(f"- `{f}`")
        lines.append("")

    # 校验规则（结构化 rules）
    if rules:
        lines += ["## 校验规则", ""]
        for r in rules:
            impl = r.get("implementation") or {}
            expr = impl.get("expression") or impl.get("template") or impl.get("expect")
            sev = _SEVERITY_CN.get(r.get("severity", ""), r.get("severity", ""))
            lines.append(f"- **{r.get('ruleId', '')} {r.get('name', '')}**（{sev} / {_IMPL_CN.get(impl.get('type', ''), '')}）"
                         + (f" — `{expr}`" if expr else ""))
        lines.append("")

    # 边界与约束
    lines += ["## 边界与约束", ""]
    constraints = parsed["constraints"] or [
        "输入信息不全时先提问澄清，禁止臆造关键参数",
        "输出不得包含原文未提供的假设，必要时标注「待确认」",
    ]
    for c in constraints:
        lines.append(f"- {c.lstrip('•-*· ')}")
    lines.append(f"- 本技能仅限 {visibility} 范围使用；执行过程与产物纳入平台审计")
    lines.append("")

    # 输出契约
    lines += ["## 输出契约", ""]
    output_reqs = parsed["output_reqs"]
    if output_reqs:
        for o in output_reqs:
            lines.append(f"- {o.lstrip('•-*· ')}")
    else:
        lines.append("- 交付结构化结果，层次清晰、可直接复核")
    # 用途若已在输出要求中体现则不重复；仅在输出要求为空时补充
    if not output_reqs:
        for p in parsed["purposes"][:5]:
            lines.append(f"- {p}")
    lines.append("- 结果末尾给出验证依据或自检结论；不使用模糊表述（如「大概」「可能」）")
    lines.append("")

    # 自检清单
    lines += ["## 自检清单", ""]
    lines += [
        "- [ ] 所有必需输入均已确认，未臆测缺失信息",
        "- [ ] 工作流每步均已执行，领域公式计算正确",
        "- [ ] 输出符合「输出契约」的格式与内容要求",
        "- [ ] 涉及校验类任务时，每条规则都有明确判定与证据",
    ]
    lines.append("")

    generated_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    return {
        "filename": f"{slug}.md",
        "content": "\n".join(lines),
        "version": version_no,
        "generatedAt": generated_at,
        "mode": "local",
        "originalPrompt": content,
        "parsed": {
            "questions": len(parsed["questions"]),
            "steps": len(parsed["steps"]),
            "formulas": len(parsed["formulas"]),
            "constraints": len(parsed["constraints"]),
            "outputReqs": len(parsed["output_reqs"]),
        },
    }


# ------------------------------------------------------------------ AI 增强

def _ai_build(skill: dict[str, Any], version: dict[str, Any] | None, local: dict[str, Any]) -> dict[str, Any] | None:
    """有真实 Key 时调用模型改写；任何异常返回 None 由调用方回退。"""
    if not settings.llm_api_key or len(settings.llm_api_key) < 20:
        return None
    content = local["originalPrompt"]
    if not content:
        return None
    system = (
        "你是 Agent Skills 规范专家，精通 Anthropic SKILL.md 编写。"
        "把用户给的提示词编译为高质量 SKILL.md 文本。"
        "要求：description 把核心用途放最前并含触发条件（≤1024字符）；"
        "正文包含意图说明、何时使用、输入要求、分步工作流、领域规则、边界约束、输出契约、自检清单；"
        "以「做什么」为主，简洁、可执行，不编造原文没有的能力；正文不超过500行。"
        "只输出 JSON：{\"markdown\": \"完整 SKILL.md 文本（含 frontmatter）\"}。"
    )
    user = (
        f"技能名称：{skill.get('name')}\n分类：{skill.get('category')}\n"
        f"自主等级：{skill.get('lLevel')}\n版本：{local['version']}\n"
        f"提示词原文：\n{content[:6000]}\n"
        f"结构化规则：{(version or {}).get('rules') or []}\n"
        "请输出编译后的 SKILL.md。"
    )
    try:
        data = llm.chat_json(system, user)
        markdown = (data.get("markdown") or "").strip()
    except Exception:
        return None
    if not markdown.startswith("---") or len(markdown) < 100:
        return None
    # 保留本地解析的元信息，替换正文与模式
    return {
        **local,
        "content": markdown,
        "mode": "ai",
        "model": settings.llm_model,
    }


# ------------------------------------------------------------------ 入口

def build_skill_md(skill: dict[str, Any], version: dict[str, Any] | None,
                   force_mode: str = "auto") -> dict[str, Any]:
    """force_mode: auto | local | ai。ai 失败自动回退 local。"""
    local = _local_build(skill, version)
    if force_mode == "ai" or force_mode == "auto":
        enhanced = _ai_build(skill, version, local)
        if enhanced:
            return enhanced
    return local
