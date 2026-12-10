"""在本地商城执行 V2-FR-005 搜索抽检。仅使用公开读取接口与独立浏览器上下文。"""
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5274"
SPU = "246"
NAME = "双人帐篷 防雨款"
NO_MATCH = "FDE-DEMO-20261204-NOMATCH-6C92"
OUTPUT = Path(__file__).parent
observations = []


@pytest.fixture(scope="module", autouse=True)
def save_observations():
    yield
    (OUTPUT / "observations.json").write_text(
        json.dumps(observations, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def read(path, **params):
    response = httpx.get(BASE + path, params=params, timeout=10, trust_env=False)
    observation = {"time": datetime.now(timezone.utc).isoformat(), "path": path,
                   "params": params, "http": response.status_code}
    observations.append(observation)
    assert response.status_code == 200
    body = response.json()
    observation.update(code=body["code"], traceId=body.get("traceId"))
    assert body["code"] == 0
    data = body["data"]
    if "records" in data:
        observation.update(total=data["total"], matches=[
            [str(item["spuId"]), item["name"]] for item in data["records"]
        ])
    return data


def test_search_01_known_product():
    detail = read("/api/products/" + SPU)
    assert detail["spu"]["name"] == NAME and len(detail["skus"]) >= 1
    found = read("/api/search", q=NAME, page=1, size=20)
    assert int(found["total"]) >= 1
    assert any(str(row["spuId"]) == SPU and row["name"] == NAME for row in found["records"])


def test_search_02_no_match():
    found = read("/api/search", q=NO_MATCH, page=1, size=20)
    assert int(found["total"]) == 0 and found["records"] == []


def test_search_03_normal_paging():
    pages = [read("/api/search", q="款", page=page, size=1) for page in (1, 2)]
    assert int(pages[0]["total"]) == int(pages[1]["total"]) >= 2
    assert all(len(data["records"]) == 1 for data in pages)
    assert pages[0]["records"][0]["spuId"] != pages[1]["records"][0]["spuId"]


@pytest.mark.parametrize("keyword,known", [(NAME, True), (NO_MATCH, False)],
                         ids=["04_known_product", "05_no_match"])
def test_search_ui(keyword, known):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page.goto(BASE + "/search")
        box = page.get_by_role("searchbox", name="搜索商品", exact=True)
        box.fill(keyword)
        with page.expect_response(lambda res: urlparse(res.url).path == "/api/search") as event:
            box.press("Enter")
        response = event.value
        assert response.status == 200
        body = response.json()
        assert body["code"] == 0
        page.wait_for_url("**/search?q=*")
        target = (page.locator(f'.search-page a[href="/product/{SPU}"]')
                  if known else page.locator(".search-page .empty-hint strong"))
        expect(target).to_contain_text(NAME if known else "没有找到相关商品")
        if known:
            assert any(str(row["spuId"]) == SPU for row in body["data"]["records"])
        else:
            assert int(body["data"]["total"]) == 0 and body["data"]["records"] == []
        observations.append({"time": datetime.now(timezone.utc).isoformat(), "ui": keyword,
                             "route": urlparse(page.url).path, "observed": target.inner_text(),
                             "http": response.status, "traceId": body.get("traceId")})
        browser.close()
