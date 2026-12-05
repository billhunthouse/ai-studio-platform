"""Java AST 提取器（scanners/java_ast，P1 地基）验收：

- 端点/动词/多 URL/参数与正则版语义一致；
- 证据行号精确；
- 注释中的"注解"不再误判成端点（正则版的已知误报）；
- scan() 集成：AST 优先、失败回退正则。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from scanners import java_ast, java_scanner

CONTROLLER = '''package com.example.order;

import org.springframework.web.bind.annotation.*;
import io.swagger.v3.oas.annotations.Operation;

@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;
    private final OrderMapper orderMapper;

    // @GetMapping("/ghost") 这是注释，不是端点
    @Operation(summary = "分页查询订单")
    @GetMapping
    public R<PageResult<OrderVO>> page(@RequestParam(required = false) Integer pageNum,
                                       @RequestParam Integer pageSize) {
        return R.ok(orderService.page(pageNum, pageSize));
    }

    @Operation(summary = "创建订单")
    @PostMapping({"", "/batch"})
    public R<Long> create(@RequestBody OrderCreateDTO dto) {
        return R.ok(orderService.create(dto));
    }

    @DeleteMapping("/{id}")
    public R<Void> delete(@PathVariable Long id) {
        orderMapper.deleteById(id);
        return R.ok();
    }
}
'''

CTRL_REL = "order-service/src/main/java/com/example/order/OrderController.java"


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    src = tmp_path / "order-service/src/main/java/com/example/order"
    src.mkdir(parents=True)
    (src / "OrderController.java").write_text(CONTROLLER, encoding="utf-8")
    return tmp_path


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_ast_endpoints_verbs_and_lines(repo: Path) -> None:
    facts = java_ast.parse_controller(repo / CTRL_REL, repo, permit=[])
    assert facts is not None
    by_path = {(f.method, f.path): f for f in facts}
    # 类前缀拼接 + 多 URL 展开；注释里的 @GetMapping("/ghost") 不产生端点
    assert "/ghost" not in by_path and "/api/orders/ghost" not in by_path
    assert ("GET", "/api/orders") in by_path
    assert ("POST", "/api/orders/batch") in by_path
    assert ("DELETE", "/api/orders/{id}") in by_path
    # 证据行号：方法声明起点（@Operation 注解行，第 14 行）
    page = by_path[("GET", "/api/orders")]
    assert page.line == 14, f"期望行号 14，实际 {page.line}"
    assert page.summary == "分页查询订单"
    assert page.controller_class == "OrderController"
    assert page.controller_method == "page"
    # 参数语义与正则版一致
    names = {p["name"]: p for p in page.params}
    assert names["pageNum"]["required"] is False
    assert names["pageSize"]["required"] is True
    create = by_path[("POST", "/api/orders/batch")]
    assert create.body_type == "OrderCreateDTO"


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_scan_prefers_ast_with_lines(repo: Path) -> None:
    _tables, apis, _sha = java_scanner.scan(repo)
    assert apis and all(a.line > 0 for a in apis)
    assert {a.path for a in apis} == {
        "/api/orders", "/api/orders/batch", "/api/orders/{id}"}


def test_scan_falls_back_when_ast_returns_none(repo: Path, monkeypatch) -> None:
    """AST 单文件失败 → 回退正则，结果与正则版一致（行号为 0 占位）。"""
    monkeypatch.setattr(java_ast, "parse_controller",
                        lambda *a, **k: None, raising=True)
    _tables, apis, _sha = java_scanner.scan(repo)
    paths = {a.path for a in apis}
    assert {"/api/orders", "/api/orders/batch", "/api/orders/{id}"} <= paths
