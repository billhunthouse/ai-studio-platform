"""Configuration-driven browser acceptance for the platform runtime report."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser(description="Accept a configured runtime report in a real browser")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--trial", type=Path, required=True)
    parser.add_argument("--run", required=True, help="Completed platform run id")
    args = parser.parse_args()

    config = json.loads(args.config.read_text(encoding="utf-8"))
    creds_path = args.config.parents[3] / ".planning/2026-12-06-agent-platform-acceptance/platform/credentials.json"
    creds = json.loads(creds_path.read_text(encoding="utf-8"))
    ui = config["platformUi"]
    project_id = config["target"].get("projectId", "default")
    url = ui["baseUrl"].rstrip("/") + ui["runtimePath"].format(projectId=quote(project_id), runId=quote(args.run))
    out = args.trial
    out.mkdir(parents=True, exist_ok=True)
    result = {"url": url, "runId": args.run, "checks": [], "pageErrors": []}

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport=config["browser"]["desktopViewport"])
        page.on("pageerror", lambda error: result["pageErrors"].append(str(error)))
        page.goto(url, wait_until="domcontentloaded")
        login_email = page.get_by_label("邮箱", exact=True)
        try:
            expect(login_email).to_be_visible(timeout=20000)
            login_email.fill(creds["email"])
            page.get_by_label("密码", exact=True).fill(creds["password"])
            page.get_by_role("button", name="登录", exact=True).click()
            expect(login_email).not_to_be_visible(timeout=20000)
        except AssertionError:
            # A pre-authenticated context may already be on the protected page.
            if not page.get_by_text(ui["reportText"], exact=True).is_visible():
                raise
        expect(page.locator("body")).to_contain_text(ui["reportText"], timeout=20000)
        if ui.get("runEvidenceText"):
            expect(page.locator("body")).to_contain_text(ui["runEvidenceText"], timeout=20000)
        result["finalUrl"] = page.url
        result["checks"].append({"viewport": "desktop", "horizontalOverflow": page.evaluate("document.documentElement.scrollWidth > innerWidth"), "runtimeUrl": url})
        page.screenshot(path=str(out / "runtime-report-desktop.png"), full_page=True)

        page.set_viewport_size(config["browser"]["mobileViewport"])
        overflow = page.evaluate("document.documentElement.scrollWidth > innerWidth")
        result["checks"].append({"viewport": "mobile", "horizontalOverflow": overflow})
        page.screenshot(path=str(out / "runtime-report-mobile.png"), full_page=True)
        browser.close()

    result["status"] = "passed" if not result["pageErrors"] and not any(item["horizontalOverflow"] for item in result["checks"]) else "failed"
    (out / "browser-acceptance.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    if result["status"] != "passed":
        raise SystemExit(json.dumps(result, ensure_ascii=False))
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
