"""scan_profile 去硬编码（P1）验收：

- 画像合并/校验/启发式；
- 库名进入表 ID；鉴权前缀可配；
- scan() 应用模块→服务映射；repos.update_profile 落库与校验。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from scanners import java_ast, java_scanner
from scanners.profile import DEFAULT_PROFILE, from_repo, validate_profile


def test_service_for_heuristic() -> None:
    p = DEFAULT_PROFILE
    assert p.service_for("shang-commerce") == "commerce-service"   # 默认映射
    assert p.service_for("acme-order") == "order-service"          # 多段取末段
    assert p.service_for("order-service") == "order-service"       # 已是服务名不再追加
    assert p.service_for("billing") == "billing-service"           # 单段直接加后缀
    assert p.service_for("") == ""


def test_from_repo_merges_overrides() -> None:
    p = from_repo({"scanProfile": {
        "database": "acme_mall",
        "moduleServices": {"acme-order": "order-svc"},
        "adminPrefix": "/manage/",
        "resourceCn": {"orders": "订单"},
    }})
    assert p.database == "acme_mall"
    assert p.service_for("acme-order") == "order-svc"
    # 默认映射仍在（覆盖是叠加不是替换）
    assert p.service_for("shang-commerce") == "commerce-service"
    assert p.admin_prefix == "/manage/"
    assert p.resource_cn == {"orders": "订单"}


def test_validate_profile_rejects_bad_input() -> None:
    with pytest.raises(ValueError, match="未知配置键"):
        validate_profile({"hack": {}})
    with pytest.raises(ValueError, match="database"):
        validate_profile({"database": "1bad-name!"})
    with pytest.raises(ValueError, match="adminPrefix"):
        validate_profile({"adminPrefix": "admin"})
    ok = validate_profile({"database": "acme_mall", "moduleServices": {"a": "b"}})
    assert ok["database"] == "acme_mall"


ENTITY = '''package com.acme.order.entity;

import com.baomidou.mybatisplus.annotation.*;

@TableName("order_info")
public class OrderEntity {
    @TableId
    private Long id;
    private String orderNo;
}
'''

CONTROLLER = '''package com.acme.order;

import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/manage/users")
public class UserController {
    @GetMapping("/{id}")
    public R<UserVO> detail(@PathVariable Long id) {
        return R.ok();
    }
}
'''


@pytest.fixture()
def acme_repo(tmp_path: Path) -> Path:
    base = tmp_path / "acme-order/src/main/java/com/acme/order"
    (base / "entity").mkdir(parents=True)
    (base / "entity/OrderEntity.java").write_text(ENTITY, encoding="utf-8")
    (base / "UserController.java").write_text(CONTROLLER, encoding="utf-8")
    return tmp_path


def test_table_id_uses_profile_database(acme_repo: Path) -> None:
    profile = from_repo({"scanProfile": {"database": "acme_mall"}})
    fact = java_scanner.parse_entity(
        acme_repo / "acme-order/src/main/java/com/acme/order/entity/OrderEntity.java",
        acme_repo, profile)
    assert fact is not None
    assert fact.id == "table:acme_mall:public:order_info"
    # 默认画像保持存量 ID 格式
    fact2 = java_scanner.parse_entity(
        acme_repo / "acme-order/src/main/java/com/acme/order/entity/OrderEntity.java",
        acme_repo)
    assert fact2 is not None and fact2.id == "table:shang_mall:public:order_info"


def test_scan_applies_module_service_profile(acme_repo: Path) -> None:
    profile = from_repo({"scanProfile": {"moduleServices": {"acme-order": "order-svc"}}})
    _tables, apis, _sha = java_scanner.scan(acme_repo, profile=profile)
    assert apis and all(a.service == "order-svc" for a in apis)
    # 无画像时走通用启发式（不含仓库特定假设）
    _t2, apis2, _s2 = java_scanner.scan(acme_repo)
    assert apis2 and all(a.service == "order-service" for a in apis2)


@pytest.mark.skipif(not java_ast.available(), reason="tree-sitter 未安装")
def test_admin_prefix_configurable(acme_repo: Path) -> None:
    ctrl = acme_repo / "acme-order/src/main/java/com/acme/order/UserController.java"
    default_facts = java_ast.parse_controller(ctrl, acme_repo, permit=[])
    assert default_facts and default_facts[0].auth == "login:customer"  # 非 /admin/ 前缀
    profile = from_repo({"scanProfile": {"adminPrefix": "/manage/"}})
    facts = java_ast.parse_controller(ctrl, acme_repo, permit=[], profile=profile)
    assert facts and facts[0].auth == "login:admin"


def test_update_profile_roundtrip() -> None:
    from app import repos as repos_service

    pid = "P-PROFILE"
    repo = repos_service.create_repo(
        pid, name="订单服务", url="/tmp/acme-order", branch="main", actor="tester")
    try:
        updated = repos_service.update_profile(pid, repo["id"], {
            "database": "acme_mall", "moduleServices": {"acme-order": "order-svc"}})
        assert updated["scanProfile"]["database"] == "acme_mall"
        again = repos_service.get_repo(pid, repo["id"])
        assert again["scanProfile"]["moduleServices"] == {"acme-order": "order-svc"}
        # 资源词典合并到项目级（需求挖掘用）
        repos_service.update_profile(pid, repo["id"], {"resourceCn": {"orders": "订单"}})
        assert repos_service.resource_names_for(pid) == {"orders": "订单"}
        # 非法键被拒
        from fastapi import HTTPException
        with pytest.raises(HTTPException):
            repos_service.update_profile(pid, repo["id"], {"badKey": 1})
    finally:
        from app.store import store
        store.delete("repos", repo["id"])
