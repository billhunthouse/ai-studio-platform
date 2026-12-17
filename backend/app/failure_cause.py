"""失败原因归因：环境不稳定 / 脚本失败 / 疑似缺陷 / 待判定。

在现有技术聚类（鉴权/路由/参数/服务端/网络/断言）之上给出面向行动的三层结论，
纯规则、可复现；AI 只能解释，不能改写这里的判定。
"""
from __future__ import annotations

from typing import Any

CAUSE_LABELS = {
    "environment": "环境不稳定",
    "script": "脚本/用例问题",
    "bug": "疑似缺陷",
    "unknown": "待判定",
}
FAILURE_VERDICTS = {"不符", "无法执行", "失败", "部分可执行"}

_NETWORK = ("连接", "超时", "拒绝", "unreachable", "connection", "timeout", "refused",
            "name or service", "network", "econn", "dns", "502", "503", "504", "429",
            "服务不可用", "网关", "限流")
_SCRIPT = ("脚本", "选择器", "元素未找到", "element not found", "selector", "strict mode",
           "page object", "未绑定", "绑定", "语法", "fixture", "用例定义", "路径参数",
           "占位符", "请求体", "构造", "缺少测试数据", "未找到样本", "无法解析",
           "no such element", "timeout waiting for locator", "not clickable")
_AUTH = ("401", "403", "未认证", "无权限", "token", "凭据", "登录", "unauthorized", "forbidden")
_ASSERT = ("断言", "期望", "实际", "业务码", "code 不符", "状态码")


def _text(item: dict[str, Any]) -> str:
    parts = [item.get("detail"), item.get("error"), item.get("message")]
    for failure in item.get("failures") or []:
        if isinstance(failure, dict):
            parts.extend([failure.get("error"), failure.get("detail"), failure.get("message")])
    for step in item.get("steps") or []:
        if isinstance(step, dict) and step.get("status") not in (None, "passed", "通过"):
            parts.extend([step.get("detail"), step.get("raw"), step.get("error")])
    return " ".join(str(part) for part in parts if part).lower()


def _http(item: dict[str, Any]) -> int | None:
    value = item.get("http")
    if value is None and isinstance(item.get("response"), dict):
        value = item["response"].get("http")
    if value is None and isinstance(item.get("actual"), dict):
        value = item["actual"].get("http")
    return value if isinstance(value, int) else None


def classify(item: dict[str, Any], source: str = "api") -> dict[str, str] | None:
    """返回 {cause,causeLabel,reason,confidence}；非失败返回 None。"""
    verdict = str(item.get("verdict") or item.get("result") or "")
    if verdict not in FAILURE_VERDICTS:
        return None
    text = _text(item)
    http = _http(item)
    category = str(item.get("category") or "")

    # 1) 服务未发出/网络类：先判环境，避免把超时当业务缺陷。
    if http in (-1, 0) or (http is None and any(hint in text for hint in _NETWORK)):
        return {"cause": "environment", "causeLabel": CAUSE_LABELS["environment"],
                "reason": "请求未到达服务或网络中断（连接/超时/网关错误），优先检查环境与依赖。",
                "confidence": "high"}
    if http in (502, 503, 504, 429) or any(hint in text for hint in ("502", "503", "504", "429", "限流", "服务不可用")):
        return {"cause": "environment", "causeLabel": CAUSE_LABELS["environment"],
                "reason": f"服务网关/依赖不稳定（HTTP {http or '未知'}），不是业务断言结论。",
                "confidence": "high"}

    # 2) 凭据/登录/权限：属于环境或测试账号配置。
    if http in (401, 403) or any(hint in text for hint in _AUTH):
        return {"cause": "environment", "causeLabel": CAUSE_LABELS["environment"],
                "reason": "认证或权限不可用（凭据过期/账号无权限/环境登录失败）。",
                "confidence": "high"}

    # 3) 脚本/用例本身不可执行：选择器、绑定、构造、语法、缺少测试数据。
    if source in ("webui", "app") and any(hint in text for hint in _SCRIPT):
        return {"cause": "script", "causeLabel": CAUSE_LABELS["script"],
                "reason": "自动化脚本或页面绑定失败（选择器/步骤/页面对象），需修脚本。",
                "confidence": "high"}
    if verdict == "无法执行" and any(hint in text for hint in _SCRIPT):
        return {"cause": "script", "causeLabel": CAUSE_LABELS["script"],
                "reason": "用例无法执行：参数/请求体/测试数据或用例定义不完整。",
                "confidence": "high"}
    if http == 404:
        return {"cause": "script", "causeLabel": CAUSE_LABELS["script"],
                "reason": "接口路径不存在或用例路径漂移，先核对用例定义/契约。",
                "confidence": "medium"}

    # 4) 服务端 5xx / 业务断言不符：疑似缺陷（可复现、响应完整）。
    if http is not None and http >= 500:
        return {"cause": "bug", "causeLabel": CAUSE_LABELS["bug"],
                "reason": f"服务端返回 HTTP {http}，响应已到达；按缺陷复现并抓取服务日志。",
                "confidence": "high"}
    if category in ("断言", "服务端") or any(hint in text for hint in _ASSERT):
        return {"cause": "bug", "causeLabel": CAUSE_LABELS["bug"],
                "reason": "服务正常响应但业务结果与期望不符，属于疑似缺陷。",
                "confidence": "medium"}

    # 5) 请求参数类：可能是用例构造错误，也可能是服务端校验缺失，交给人工快速判定。
    if category == "请求参数" or (http is not None and 400 <= http < 500):
        if any(hint in text for hint in ("参数", "请求体", "构造", "缺失", "格式")):
            return {"cause": "script", "causeLabel": CAUSE_LABELS["script"],
                    "reason": "请求参数/请求体与契约不一致，先修用例参数。",
                    "confidence": "medium"}
        return {"cause": "bug", "causeLabel": CAUSE_LABELS["bug"],
                "reason": "服务端返回 4xx，但期望与契约不一致，需确认是校验缺陷还是用例错误。",
                "confidence": "low"}

    return {"cause": "unknown", "causeLabel": CAUSE_LABELS["unknown"],
            "reason": "证据不足，无法确定是环境、脚本还是业务缺陷；请查看请求/响应与日志。",
            "confidence": "low"}


def annotate(results: list[dict[str, Any]], source: str = "api") -> list[dict[str, Any]]:
    for item in results:
        result = classify(item, source)
        if result:
            item["failureCause"] = result["cause"]
            item["failureCauseLabel"] = result["causeLabel"]
            item["failureReason"] = result["reason"]
            item["failureConfidence"] = result["confidence"]
    return results


def summarize(results: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"environment": 0, "script": 0, "bug": 0, "unknown": 0}
    for item in results:
        cause = item.get("failureCause")
        if cause in counts:
            counts[cause] += 1
    return counts
