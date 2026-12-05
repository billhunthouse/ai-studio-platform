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


# ---------------------------------------------------------------- 实体 AST 化

ENTITY = '''package com.example.order.entity;

import com.baomidou.mybatisplus.annotation.*;
import io.swagger.v3.oas.annotations.media.Schema;

@TableName(value = "order_info", schema = "commerce")
public class OrderEntity extends BaseEntity {

    @TableId
    private Long id;

    @Schema(description = "订单号")
    private String orderNo;

    @Schema(description = "总金额")
    private BigDecimal totalAmount;

    @TableField(exist = false)
    private String transientNote;

    private static final long serialVersionUID = 1L;
}
'''


@pytest.fixture()
def entity_repo(tmp_path: Path) -> Path:
    src = tmp_path / "order-service/src/main/java/com/example/order/entity"
    src.mkdir(parents=True)
    (src / "OrderEntity.java").write_text(ENTITY, encoding="utf-8")
    return tmp_path


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_ast_entity_columns(entity_repo: Path) -> None:
    fact = java_ast.parse_entity(
        entity_repo / "order-service/src/main/java/com/example/order/entity/OrderEntity.java",
        entity_repo)
    assert fact is not None
    assert fact.name == "order_info" and fact.schema == "commerce"
    assert fact.line == 6  # 类声明起点（@TableName 注解行）
    cols = {c["name"]: c for c in fact.columns}
    assert "created_at" in cols and cols["id"]["primaryKey"] is True
    assert cols["order_no"]["comment"] == "订单号"
    assert cols["total_amount"]["type"].startswith("numeric")
    assert "transient_note" not in cols and "serial_version_uid" not in cols


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_scan_entity_prefers_ast(entity_repo: Path) -> None:
    tables, _apis, _sha = java_scanner.scan(entity_repo)
    assert len(tables) == 1 and tables[0].line > 0
    assert tables[0].name == "order_info"


def test_ast_entity_none_falls_back(entity_repo: Path, monkeypatch) -> None:
    """AST 返回 None（失败/非实体）→ 正则版结果兜底。"""
    monkeypatch.setattr(java_ast, "parse_entity", lambda *a, **k: None, raising=True)
    tables, _apis, _sha = java_scanner.scan(entity_repo)
    assert len(tables) == 1 and tables[0].name == "order_info"
    assert tables[0].line == 0  # 正则版无行号


# ---------------------------------------------------------------- 调用图 AST 化

CALLS_SRC = '''package com.example.order;

public class OrderService {

    private final OrderMapper orderMapper;

    public Long create(OrderCreateDTO dto) {
        validate(dto);
        orderMapper.insert(dto);
        // IdGenerator.next() 注释里的调用不算
        String s = "orderMapper.fake()";
        return IdGenerator.next();
    }

    private void validate(OrderCreateDTO dto) {
        if (dto == null) {
            throw new IllegalArgumentException();
        }
    }
}
'''


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_ast_parse_methods() -> None:
    methods = java_ast.parse_methods(CALLS_SRC, "src/OrderService.java")
    assert methods is not None
    by_id = {m["id"]: m for m in methods}
    assert set(by_id) == {"OrderService#create", "OrderService#validate"}
    create = by_id["OrderService#create"]
    assert create["line"] == 7 and create["endLine"] == 13
    names = {(c["recv"], c["name"]) for c in create["calls"]}
    assert ("", "validate") in names and ("", "insert") in names
    assert ("IdGenerator", "next") in names
    assert not any(c["name"] == "fake" for c in create["calls"])


def test_callgraph_prefers_ast() -> None:
    from app import callgraph
    methods = callgraph._parse_methods(CALLS_SRC, "src/OrderService.java")
    by_id = {m["id"]: m for m in methods}
    assert "OrderService#create" in by_id
    create = by_id["OrderService#create"]
    assert not any(c["name"] == "fake" for c in create["calls"])


def test_lang_spec_drives_extraction() -> None:
    """spec 表是提取器知识的唯一来源：改表即改行为。"""
    from scanners.lang_specs import JAVA, spec_for
    assert spec_for("java") is JAVA
    assert JAVA.mapping_annotations["GetMapping"] == "GET"
    assert JAVA.entity_annotation == "TableName"
    assert java_ast._SPEC is JAVA


# ---------------------------------------------------------------- 单文件 quarantine（P2）

def test_scan_quarantine_isolates_bad_file(tmp_path: Path, monkeypatch) -> None:
    """单文件解析崩溃被隔离：记入 quarantine，其余文件正常产出。"""
    base = tmp_path / "svc/src/main/java/com/acme"
    base.mkdir(parents=True)
    (base / "GoodController.java").write_text(
        "import org.springframework.web.bind.annotation.GetMapping;\n"
        "public class GoodController {\n"
        "    @GetMapping(\"/api/good\")\n"
        "    public String g() { return \"ok\"; }\n"
        "}\n", encoding="utf-8")
    (base / "BadController.java").write_text("public class BadController {}\n",
                                             encoding="utf-8")

    def _flaky(path, repo, permit, profile=None):
        if path.name.startswith("Bad"):
            raise RuntimeError("boom")
        return None  # 其余回退正则

    monkeypatch.setattr(java_ast, "parse_controller", _flaky, raising=True)
    quarantine: list[dict[str, str]] = []
    _tables, apis, _sha = java_scanner.scan(tmp_path, quarantine=quarantine)
    assert len(quarantine) == 1
    assert quarantine[0]["file"].endswith("BadController.java")
    assert "boom" in quarantine[0]["error"]
    assert any(a.controller_class == "GoodController" for a in apis)
