"""完全本地的下单付款合成场景，不连接支付网关、数据库或外部业务服务。"""
from copy import deepcopy
from decimal import Decimal

REQUIREMENT = """目标是让已登录会员完成下单和模拟支付，并准确看到订单状态。
仅订单所有者可操作；订单金额必须大于 0 元，库存不足或重复支付必须拒绝。
当订单为待支付且支付回调被接受，则订单状态须在一个事务内更新为已支付；重复回调不得重复记账。
验收：合成订单金额 128.50 元。Given 待支付订单 When 完成模拟支付 Then 订单为已支付且记账一次；支付失败时保持待支付。"""

CHANGES = [
    {"id": "ORDER-CREATE", "precondition": "会员已登录且有库存", "action": "创建 128.50 元合成订单", "expected": "订单为待支付且金额准确"},
    {"id": "PAY-CALLBACK", "precondition": "存在待支付合成订单", "action": "处理模拟支付回调", "expected": "订单状态同步为已支付"},
    {"id": "ORDER-CANCEL", "precondition": "订单未支付且未发货", "action": "取消订单并释放库存", "expected": "订单状态更新为已取消"},
    {"id": "REFUND", "precondition": "订单已支付且未发货", "action": "发起退款并回写状态", "expected": "订单状态更新为已退款"},
    {"id": "ORDER-QUERY", "precondition": "存在任意状态订单", "action": "查询订单详情", "expected": "返回订单金额、状态和明细"},
    {"id": "STOCK-LOCK", "precondition": "商品库存充足", "action": "下单时锁定库存", "expected": "库存扣减且不超卖"},
]

FLOWS = [
    {"id": "ORDER-PAY-FLOW", "precondition": "会员已登录且有库存", "steps": ["创建合成订单", "执行模拟支付", "核对订单状态"], "expected": "订单从待支付更新为已支付"},
    {"id": "PAY-FAILURE-FLOW", "precondition": "存在待支付订单且支付通道异常", "steps": ["创建订单", "支付失败", "核对订单状态"], "expected": "订单保持待支付且不记账"},
    {"id": "DUPLICATE-CALLBACK-FLOW", "precondition": "订单已支付且已记账一次", "steps": ["重复提交相同支付回调", "检查记账次数"], "expected": "拒绝重复回调，记账次数仍为 1"},
    {"id": "REFUND-FLOW", "precondition": "订单已支付且未发货", "steps": ["发起退款", "核对订单状态"], "expected": "订单状态更新为已退款且金额一致"},
    {"id": "CANCEL-FLOW", "precondition": "订单未支付且未发货", "steps": ["取消订单", "核对库存"], "expected": "订单状态更新为已取消且库存恢复"},
    {"id": "QUERY-FLOW", "precondition": "存在任意状态订单", "steps": ["查询订单详情", "核对响应字段"], "expected": "返回订单号、金额、状态和明细"},
]

APIS = [
    {"id": "API-ORDER-CREATE", "precondition": "会员已登录且有库存", "method": "POST", "path": "/orders", "expectedStatus": 201, "expected": "创建订单成功并返回订单号"},
    {"id": "API-ORDER-LIST", "precondition": "会员已登录", "method": "GET", "path": "/orders", "expectedStatus": 200, "expected": "返回当前用户订单列表"},
    {"id": "API-ORDER-DETAIL", "precondition": "存在订单", "method": "GET", "path": "/orders/{id}", "expectedStatus": 200, "expected": "返回订单详情"},
    {"id": "API-ORDER-PAY", "precondition": "存在待支付订单", "method": "POST", "path": "/orders/{id}/pay", "expectedStatus": 200, "expected": "支付受理成功"},
    {"id": "API-PAY-CALLBACK", "precondition": "支付通道回调可达", "method": "POST", "path": "/payments/callback", "expectedStatus": 200, "expected": "回调处理成功且幂等"},
    {"id": "API-ORDER-CANCEL", "precondition": "订单未支付且未发货", "method": "POST", "path": "/orders/{id}/cancel", "expectedStatus": 200, "expected": "订单取消成功"},
    {"id": "API-ORDER-REFUND", "precondition": "订单已支付且未发货", "method": "POST", "path": "/orders/{id}/refund", "expectedStatus": 200, "expected": "退款受理成功"},
    {"id": "API-ORDER-SHIP", "precondition": "订单已支付且有库存", "method": "POST", "path": "/orders/{id}/ship", "expectedStatus": 200, "expected": "订单发货成功"},
    {"id": "API-ORDER-INVOICE", "precondition": "订单已支付", "method": "POST", "path": "/orders/{id}/invoice", "expectedStatus": 200, "expected": "发票开具成功"},
    {"id": "API-ORDER-ITEMS", "precondition": "存在订单", "method": "POST", "path": "/orders/{id}/items", "expectedStatus": 200, "expected": "订单明细更新成功"},
    {"id": "API-ORDER-STATUS", "precondition": "存在订单且状态允许变更", "method": "PATCH", "path": "/orders/{id}/status", "expectedStatus": 200, "expected": "订单状态更新成功"},
    {"id": "API-PAYMENT-DETAIL", "precondition": "存在支付记录", "method": "GET", "path": "/payments/{id}", "expectedStatus": 200, "expected": "返回支付详情"},
]


def _steps(item, kind):
    if kind == "changes":
        return [item["action"]]
    if kind == "flows":
        return item["steps"]
    return [f"{item['method']} {item['path']}"]


def _criteria(items, kind):
    return [
        {
            "id": item["id"],
            "expectation": item["expected"],
            "precondition": item.get("precondition", ""),
            "steps": _steps(item, kind),
        }
        for item in items
    ]


def _constraints(items, kind):
    if kind == "changes":
        invalid = "缺少前置条件或权限不足"
        error = "操作被拒绝或订单状态不变"
    elif kind == "flows":
        invalid = "流程中断或状态不一致"
        error = "流程回滚或保持原状态"
    else:
        invalid = "未授权或参数缺失"
        error = "HTTP 401/400，请求被拒绝"
    return [
        {
            "id": item["id"],
            "invalid_input": invalid,
            "expected_error": error,
            "precondition": item.get("precondition", ""),
            "steps": _steps(item, kind),
        }
        for item in items
    ]


ANALYSIS = {
    "criteria": _criteria(CHANGES, "changes") + _criteria(FLOWS, "flows") + _criteria(APIS, "apis"),
    "constraints": _constraints(CHANGES, "changes") + _constraints(FLOWS, "flows") + _constraints(APIS, "apis"),
    "partitions": {
        "source": "API-ORDER-CREATE",
        "field": "订单金额",
        "precondition": "会员已登录且有库存",
        "action": "创建订单并检查响应",
        "validExpected": "HTTP 201，订单创建成功",
        "invalidExpected": "HTTP 400，金额无效",
        "valid": ["0.01", "100", "100000"],
        "invalid": ["0", "-1", "空字符串", "超长字符串"],
    },
    "interval": {
        "source": "API-ORDER-CREATE",
        "field": "订单金额",
        "precondition": "会员已登录且有库存",
        "action": "创建订单并检查响应",
        "validExpected": "HTTP 201，订单创建成功",
        "invalidExpected": "HTTP 400，金额越界",
        "minimum": 0,
        "maximum": 100000,
    },
    "decision": {
        "source": "API-ORDER-STATUS",
        "field": "订单状态流转",
        "precondition": "存在待支付、已支付、已取消或已退款订单",
        "action": "提交状态变更并检查响应",
        "conditions": ["订单存在", "当前状态允许变更", "操作者是订单所有者"],
        "rows": [
            {"when": [True, True, True], "then": "状态更新成功", "caseType": "正向"},
            {"when": [True, True, False], "then": "HTTP 403，无权操作", "caseType": "负向"},
            {"when": [True, False, True], "then": "HTTP 409，状态不允许变更", "caseType": "负向"},
            {"when": [True, False, False], "then": "HTTP 403/409，请求被拒绝", "caseType": "负向"},
            {"when": [False, True, True], "then": "HTTP 404，订单不存在", "caseType": "负向"},
            {"when": [False, True, False], "then": "HTTP 404/403，请求被拒绝", "caseType": "负向"},
            {"when": [False, False, True], "then": "HTTP 404/409，请求被拒绝", "caseType": "负向"},
            {"when": [False, False, False], "then": "HTTP 404/403/409，请求被拒绝", "caseType": "负向"},
        ],
    },
}

IMPACT = {"changes": CHANGES, "flows": FLOWS, "apis": APIS, "analysis": ANALYSIS}

AUTOMATION = {
    "api": {"path": "/orders/ORD-SYNTH-001", "expected_status": 200},
    "sourceCode": "def test_paid_order():\n    assert order.status == 'PAID'\n    assert order.ledger_entries == 1\n",
}


def verify_order_payment(*, inject_sync_failure: bool = True) -> dict:
    """用可变故障点验证状态机；这不是支付实现，也没有真实资金副作用。"""
    order = {"id": "ORD-SYNTH-001", "amount": Decimal("128.50"), "status": "PENDING", "ledger_entries": 0}
    checks = [{"id": "ORDER-CREATE", "passed": order["amount"] == Decimal("128.50") and order["status"] == "PENDING"}]
    payment_accepted = True
    if payment_accepted and not inject_sync_failure:
        order["status"] = "PAID"
    if payment_accepted:
        order["ledger_entries"] += 1
    checks.append({"id": "PAY-IDEMPOTENCY", "passed": order["ledger_entries"] == 1})
    synchronized = order["status"] == "PAID"
    checks.append({"id": "PAY-CALLBACK", "passed": synchronized,
                   "error": "" if synchronized else "AssertionError: expected PAID, actual PENDING"})
    failed = [row for row in checks if not row["passed"]]
    return {
        "mode": "local-synthetic", "realPayment": False, "externalServices": False,
        "injectedFault": "支付回调漏写订单状态" if inject_sync_failure else None,
        "order": {**order, "amount": str(order["amount"])},
        "checks": checks, "passed": not failed,
        "summary": f"合成场景执行 {len(checks)} 项，{len(failed)} 项失败" if failed else f"合成场景 {len(checks)} 项全部通过",
    }


def demo_inputs() -> dict:
    return deepcopy({"requirement": REQUIREMENT, "impact": IMPACT, "automation": AUTOMATION})
