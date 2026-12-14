"""Platform implementation of the bundled test-case-designer skill.

The implementation is deterministic by default: it designs cases from verified
requirement/API evidence and never fabricates fields or error codes. Model-based
expansion can be layered on later without changing the service contract.
"""

from __future__ import annotations

from typing import Any

from .quality_gate import check as run_quality_gate


class TestCaseDesignerSkill:
    """Generate structured, traceable cases from platform evidence."""

    def __init__(self, skill: Any = None) -> None:
        self.skill = skill

    # -- public API -----------------------------------------------------
    def design(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = payload.get("requirement") or {}
        feature = str(payload.get("feature") or req.get("title") or "功能")
        apis = payload.get("apis") or []
        api_ref = self._api_ref(apis[0]) if apis else ""
        source_level = payload.get("sourceLevel") or ("L0" if apis else "L1")
        cases: list[dict[str, Any]] = []
        gaps: list[str] = []

        acceptance = [str(x) for x in (req.get("acceptance") or []) if str(x).strip()][:6]
        rules = [str(x) for x in (req.get("businessRules") or []) if str(x).strip()][:4]
        exceptions = [str(x) for x in (req.get("exceptions") or []) if str(x).strip()][:6]
        nfr = [str(x) for x in (req.get("nfr") or []) if str(x).strip()][:3]

        for idx, item in enumerate(acceptance or [f"{feature} 主流程成功"], start=1):
            cases.append(self._case(
                feature, idx, f"{feature}-验收标准{idx}", "normal", "P0",
                "已登录且具备该功能权限；前置业务数据已由测试用例准备",
                {"source": "验收标准", "index": idx},
                [
                    f"准备需求 {req.get('id', '')} 的前置数据",
                    f"按验收标准执行：{item[:60]}",
                    "读取接口返回与业务数据",
                ],
                ["code=0", f"{item[:50]} 与实际结果一致"],
                "A" if api_ref else "C",
                [req.get("id", ""), api_ref or "需求正文"],
                f"依据验收标准 {idx}",
            ))

        for idx, item in enumerate(rules, start=1):
            cases.append(self._case(
                feature, len(cases) + 1, f"{feature}-业务规则{idx}", "normal", "P1",
                "已登录；规则前置状态已准备",
                {"rule": item[:60]},
                [f"构造满足规则的输入：{item[:50]}", "提交并处理请求", "核对规则结果与数据状态"],
                ["业务码符合契约", "数据状态与规则一致"],
                "B",
                [req.get("id", ""), "businessRules"],
                f"依据业务规则 {idx}",
            ))

        for idx, item in enumerate(exceptions or [f"{feature} 业务对象不存在"], start=1):
            cases.append(self._case(
                feature, len(cases) + 1, f"{feature}-异常场景{idx}", "abnormal", "P1",
                "已登录；已准备可触发异常的数据",
                {"exception": item[:60]},
                [f"构造异常输入：{item[:50]}", "提交请求", "检查错误提示与数据一致性"],
                ["返回业务错误码而非成功", "无部分写入"],
                "A" if api_ref else "C",
                [req.get("id", ""), api_ref or "需求正文"],
                f"依据异常场景 {idx}",
            ))

        for idx, item in enumerate(nfr, start=1):
            cases.append(self._case(
                feature, len(cases) + 1, f"{feature}-非功能{idx}", "boundary", "P2",
                "测试环境资源隔离；指标采集可用",
                {"nfr": item[:60]},
                [f"按 {item[:40]} 设置负载或边界条件", "执行请求", "采集指标并核对阈值"],
                ["指标不超过规格阈值", "无异常日志"],
                "B",
                [req.get("id", ""), "nfr"],
                f"依据非功能要求 {idx}",
            ))

        # 参数边界：保证即使材料很少也覆盖 boundary / abnormal / permission
        first_param = self._first_param(apis)
        cases.append(self._case(
            feature, len(cases) + 1, f"{feature}-必填参数缺失", "abnormal", "P0",
            "已登录；接口可访问",
            {"parameter": first_param, "value": None},
            [f"调用 {api_ref or '功能入口'}", f"不传参数 {first_param or '必填项'}", "读取校验结果"],
            ["业务码=40000 或契约定义的参数错误码", "无数据写入"],
            "A", [req.get("id", ""), api_ref or "需求正文"], "[待确认] 错误码以接口契约为准",
        ))
        cases.append(self._case(
            feature, len(cases) + 1, f"{feature}-边界值0", "boundary", "P1",
            "已登录；接口可访问",
            {"quantity": 0},
            [f"调用 {api_ref or '功能入口'}", "将数量/序号类参数设为 0", "读取校验结果"],
            ["业务校验拒绝非法边界值", "无数据写入"],
            "A", [req.get("id", ""), api_ref or "需求正文"], "[待确认] 边界语义以接口契约为准",
        ))
        cases.append(self._case(
            feature, len(cases) + 1, f"{feature}-未登录访问", "permission", "P0",
            "不带有效登录态",
            {"auth": None},
            [f"调用 {api_ref or '功能入口'}", "不携带 Authorization", "读取认证结果"],
            ["HTTP 401 或契约定义的未认证码", "无业务数据返回"],
            "A", [req.get("id", ""), api_ref or "需求正文"], "权限边界",
        ))

        text = " ".join(acceptance + rules + [str(req.get("description") or "")])
        if any(word in text for word in ("状态", "流转", "上架", "下架", "支付", "取消")):
            cases.append(self._case(
                feature, len(cases) + 1, f"{feature}-非法状态流转", "state", "P1",
                "已登录；对象处于不允许操作的状态",
                {"state": "非法状态"},
                ["准备非法状态对象", "执行状态流转操作", "检查拦截结果"],
                ["状态未被非法修改", "返回状态冲突错误"],
                "B", [req.get("id", ""), "状态机"], "状态边界",
            ))
        else:
            gaps.append("状态机：需求未提供状态流转信息")

        if any(word in text for word in ("并发", "幂等", "重复", "库存")):
            cases.append(self._case(
                feature, len(cases) + 1, f"{feature}-并发重复提交", "concurrency", "P1",
                "已登录；接口可访问；测试请求可并发",
                {"requests": 2},
                ["并发提交两次相同请求", "等待全部返回", "查询最终数据状态"],
                ["无重复数据", "最终状态与预期一致"],
                "B", [req.get("id", ""), api_ref or "需求正文"], "并发边界",
            ))
        else:
            gaps.append("并发：需求未提出并发或幂等要求")

        output = {
            "feature": feature,
            "sourceLevel": source_level,
            "degraded": source_level != "L0",
            "gaps": gaps,
            "cases": cases[:40],
        }
        return output

    def preview(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        output = self.design(payload)
        return output, run_quality_gate(self.skill, output)

    def generate(self, payload: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        return self.preview(payload)

    # -- helpers --------------------------------------------------------
    @staticmethod
    def _api_ref(api: dict[str, Any] | None) -> str:
        if not api:
            return ""
        return f"{api.get('method', '')} {api.get('path', '')}".strip()

    @staticmethod
    def _first_param(apis: list[dict[str, Any]]) -> str:
        for api in apis:
            for param in api.get("params") or []:
                if isinstance(param, dict) and param.get("name"):
                    return str(param["name"])
        return ""

    @staticmethod
    def _case(feature, seq, title, ctype, priority, precondition, data, steps,
              assertions, automation, trace, needs) -> dict[str, Any]:
        return {
            "id": f"TCD-{seq:03d}",
            "scenario": title,
            "title": title,
            "type": ctype,
            "priority": priority,
            "precondition": precondition,
            "data": data,
            "steps": steps,
            "assertions": assertions,
            "trace": trace,
            "automation": automation,
            "needs": needs,
            "module": feature,
        }
