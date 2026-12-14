"""Scanner-to-Evidence adapter contract tests."""
from __future__ import annotations

from scanners.requirement_evidence import capability, to_evidence
from scanners.results import ScanEntity, ScanResult, ScanWarning


def test_java_entities_map_to_observational_evidence() -> None:
    result = ScanResult(
        plugin="java",
        commit="abc123",
        entities=[
            ScanEntity(
                kind="api", name="POST /api/orders", file="OrderController.java",
                line=17, signature="OrderController#create",
                extra={"auth": "admin", "service": "orders"},
            ),
            ScanEntity(
                kind="table", name="public.orders", file="Order.java",
                signature="Order", extra={"service": "orders"},
            ),
        ],
    )
    evidence = to_evidence(result, snapshot_id="snap-1", repository="repo")
    assert {item["evidenceType"] for item in evidence} == {"route", "table_mapping"}
    route = next(item for item in evidence if item["evidenceType"] == "route")
    assert route["sourceKind"] == "CODE_OBSERVED"
    assert route["startLine"] == route["endLine"] == 17
    assert route["payload"]["auth"] == "admin"
    table = next(item for item in evidence if item["evidenceType"] == "table_mapping")
    assert table["startLine"] == 0
    assert "观察到表映射" in table["observation"]


def test_vue_page_maps_route_and_api_literals_deterministically() -> None:
    result = ScanResult(
        plugin="vue",
        commit="def456",
        entities=[ScanEntity(
            kind="page", name="/cart", file="@/views/CartView.vue",
            signature="购物车", extra={"apis": ["/api/cart/items", "/api/cart", "/api/cart"]},
        )],
    )
    evidence = to_evidence(result, snapshot_id="snap-2", repository="repo")
    assert [item["evidenceType"] for item in evidence].count("page_route") == 1
    literals = sorted(item["payload"]["apiLiteral"] for item in evidence
                      if item["evidenceType"] == "api_literal")
    assert literals == ["/api/cart", "/api/cart/items"]
    assert all(item["sourceKind"] == "CODE_OBSERVED" for item in evidence)


def test_go_is_detection_only_and_emits_no_evidence() -> None:
    result = ScanResult(
        plugin="go",
        summary="Go 工程已识别，解析器未接入",
        warnings=[ScanWarning(message="Go 解析器未接入，本次未提取任何资产（非失败，属能力边界）")],
    )
    assert to_evidence(result, snapshot_id="snap-3", repository="repo") == []
    report = capability(result)
    assert report["status"] == "detection_only"
    assert "未接入" in report["observations"][0]


def test_unknown_or_failed_scanner_does_not_emit_evidence() -> None:
    unknown = ScanResult(
        plugin="python", commit="ghi789",
        entities=[ScanEntity(kind="api", name="GET /api/unsafe")],
    )
    failed = ScanResult(
        plugin="java", ok=False, commit="ghi789",
        entities=[ScanEntity(kind="api", name="GET /api/partial")],
    )
    assert to_evidence(unknown, snapshot_id="snap-4", repository="repo") == []
    assert capability(unknown)["status"] == "unsupported"
    assert to_evidence(failed, snapshot_id="snap-4", repository="repo") == []
    assert capability(failed)["status"] == "unsupported"
