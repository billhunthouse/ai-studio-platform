"""失败聚类规则引擎（地基一 W3）：纯确定性规则，不调用模型。

对执行失败的用例按六类归因，聚类结果随报告落库（报告生成即定型、可复现）。
AI 归因（W4 可选增强）只能在此之上做解释，不能改变这里的判定。

分类规则（按优先级）：
1. 网络    —— 请求未发出/连接失败（HTTP=-1 或 detail 含连接类错误）
2. 鉴权    —— HTTP 401/403，或业务码 401xx/403xx
3. 路由    —— HTTP 404（接口不存在/路径漂移）
4. 服务端  —— HTTP 5xx
5. 请求参数 —— 其余 HTTP 4xx（参数校验、格式错误）
6. 断言    —— 请求成功返回但业务判定不符（默认兜底类）
"""
from __future__ import annotations

from typing import Any

CATEGORIES = ["鉴权", "路由", "请求参数", "服务端", "网络", "断言"]

# 面向人的分类原因提示（用于报告详情高亮展示）
CATEGORY_HINTS = {
    "网络": "请求未发出或连接失败，优先检查环境、地址与网络连通性",
    "鉴权": "HTTP 401/403 或未授权业务码，检查令牌、角色与登录态",
    "路由": "HTTP 404，接口不存在或路径发生漂移",
    "服务端": "HTTP 5xx，目标服务内部异常，查看服务端日志与 traceId",
    "请求参数": "HTTP 4xx，参数校验或请求格式不合法",
    "断言": "请求成功返回，但业务码、字段或数据一致性判定不符",
}

# 业务归因三分法（批次 5）：技术类别 → 业务归因的默认映射（单一来源）
# 口径：默认映射仅为线索，需人工确认；人工改判不改变技术类别（可追溯）。
TRIAGE_VALUES = ["测试数据问题", "缺陷候选", "环境问题"]
TRIAGE_BY_CATEGORY = {
    "网络": "环境问题",
    "鉴权": "测试数据问题",
    "请求参数": "测试数据问题",
    "服务端": "缺陷候选",
    "断言": "缺陷候选",
    "路由": "缺陷候选",
}


def triage_of(category: str) -> str:
    """技术类别 → 业务归因默认值。"""
    return TRIAGE_BY_CATEGORY.get(category, "缺陷候选")

_NETWORK_HINTS = ("连接", "超时", "拒绝", "unreachable", "connection", "timeout", "refused", "name or service")


def classify(item: dict[str, Any]) -> str:
    """item: {http: int|None, code: int|None, verdict: str, detail: str} -> 类别。"""
    http = item.get("http")
    code = item.get("code")
    detail = str(item.get("detail") or "")

    if http == -1 or (item.get("verdict") == "无法执行" and any(h in detail.lower() for h in _NETWORK_HINTS)):
        return "网络"
    if isinstance(http, int) and http > 0:
        if http in (401, 403):
            return "鉴权"
        if http == 404:
            return "路由"
        if http >= 500:
            return "服务端"
        if 400 <= http < 500:
            return "请求参数"
    if isinstance(code, int) and (40100 <= code < 40300 or 40300 <= code < 40400):
        return "鉴权"
    if item.get("verdict") == "无法执行":
        return "网络"
    return "断言"


def summarize(results: list[dict[str, Any]]) -> dict[str, int]:
    """对执行结果列表中的失败项聚类计数（只统计失败，不含通过/跳过）。"""
    counts: dict[str, int] = {}
    for item in results:
        if item.get("verdict") not in ("不符", "无法执行", "失败"):
            continue
        category = classify(item)
        item["category"] = category
        item["categoryHint"] = CATEGORY_HINTS.get(category, "")
        if not item.get("triage"):
            item["triage"] = triage_of(category)
        counts[category] = counts.get(category, 0) + 1
    return counts
