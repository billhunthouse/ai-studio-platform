#!/usr/bin/env python3
"""【已停用 · 禁止再运行】用户于 2026-12-05 明确要求：不得打开或使用桌面版 ChatGPT / Codex 对话。
本脚本驱动的是桌面版客户端，仅作留档；与 ChatGPT 的交互统一走豆包浏览器里的 chatgpt.com 网页版。

向已登录的 ChatGPT 桌面端提交评审请求，并保存完整回复。

依赖：ChatGPT.app 以 --remote-debugging-port=9229 运行，目标会话已打开。
用法：
  python3 scripts/chatgpt_review.py --check          # 只检查连接/额度，不发送
  python3 scripts/chatgpt_review.py --submit         # 提交评审请求并等待回复
  python3 scripts/chatgpt_review.py --submit --timeout 2400

输出：
  docs/ChatGPT评审意见-YYYY-MM-DD.md
  docs/ChatGPT评审会话记录-YYYY-MM-DD.txt
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:9229"
ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
HANDOFF = DOCS / "ChatGPT评审交接包.md"

PROMPT = f"""【正式评审任务 · 只评审不改代码】

请先完整读取交接包：
{HANDOFF}

这份交接包汇总了当前全部已完成任务的上下文、产出文档索引、关键实现逻辑、验证结果与已知缺口。需要细节时，按第 5、7 节给出的路径读取源码与文档。

请严格按交接包第 10 节《评审要求》执行：
1. 逐条识别当前实现里不完善、有漏洞、体验差、逻辑不通、不符合目标的问题；
2. 每条必须给出：编号、严重度（blocker/major/minor/suggestion）、证据（具体文件/接口/页面）、影响、改进方案、优先级（P0/P1/P2）、验收标准；
3. 必须覆盖：目标符合度、逻辑漏洞、数据与安全、AI 能力真实性、执行可靠性、体验与信息架构、工程质量、商业化/教学适配；
4. 最后给出总体结论、必须现在修的阻断项、按依赖关系排序的整改顺序。

约束：本轮只做评审，不修改任何文件，不执行构建/测试/部署/数据库变更；不确定的地方标注「需代码确认」，不要给泛泛而谈的建议。
"""


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def find_page(browser):
    candidates = []
    for ctx in browser.contexts:
        for page in ctx.pages:
            try:
                if page.url.startswith("app://-/index.html") or "chatgpt.com" in page.url:
                    candidates.append(page)
            except Exception:
                continue
    # 优先选择目标会话，避免用户切换会话后误发
    for page in candidates:
        try:
            title = page.title()
        except Exception:
            continue
        if any(k in title for k in ("测试平台", "FDE", "质量体系")):
            return page
    return candidates[0] if candidates else None


def page_text(page) -> str:
    return page.evaluate("""() => {
      const sc = document.querySelector('.thread-scroll-container') || document.querySelector('main') || document.body;
      return sc.innerText || '';
    }""")


def quota_blocked(page) -> tuple[bool, str]:
    txt = page_text(page)
    for key in ("You’re out of usage", "You're out of usage", "你已达到使用上限", "out of usage until"):
        if key in txt:
            m = re.search(r"out of usage until ([0-9:]+)", txt)
            return True, (m.group(1) if m else "unknown")
    return False, ""


def last_assistant_text(page) -> str:
    txt = page_text(page)
    if "ChatGPT 说：" not in txt:
        return ""
    parts = txt.split("ChatGPT 说：")
    tail = parts[-1]
    # 去掉结尾的输入区/额度提示
    for marker in ("\n完全访问\n", "\n请求批准\n", "\nGPT-", "\n从 Chrome 导入数据", "\nYou’re out of usage"):
        if marker in tail:
            tail = tail.split(marker)[0]
    return tail.strip()


def wait_for_reply(page, before: str, timeout_s: int) -> str:
    deadline = time.time() + timeout_s
    last = ""
    stable_since = None
    started = False
    while time.time() < deadline:
        cur = last_assistant_text(page)
        if cur and cur != before:
            started = True
            if cur == last:
                if stable_since is None:
                    stable_since = time.time()
                elif time.time() - stable_since > 45:
                    return cur
            else:
                last = cur
                stable_since = None
        time.sleep(8)
    return last


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--timeout", type=int, default=2400)
    args = ap.parse_args()
    if not (args.check or args.submit):
        ap.print_help()
        return 1

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        page = find_page(browser)
        if page is None:
            print(json.dumps({"ok": False, "error": "未找到 ChatGPT 页面"}, ensure_ascii=False))
            return 3

        info = {"ok": True, "time": now(), "url": page.url, "title": page.title()}
        blocked, reset = quota_blocked(page)
        info["quota_blocked"] = blocked
        info["quota_reset"] = reset
        if args.check:
            print(json.dumps(info, ensure_ascii=False, indent=2))
            return 0
        if blocked:
            # 额度可能刚恢复但页面状态未刷新，重载一次再判断
            try:
                page.reload(wait_until="domcontentloaded", timeout=30000)
                time.sleep(5)
                blocked, reset = quota_blocked(page)
                info["quota_blocked"] = blocked
                info["quota_reset"] = reset
                info["reloaded"] = True
            except Exception as exc:
                info["reload_error"] = str(exc)
        if blocked:
            print(json.dumps({**info, "ok": False, "error": "额度未恢复，拒绝发送"}, ensure_ascii=False, indent=2))
            return 2

        before = last_assistant_text(page)
        composer = page.locator('[contenteditable="true"]').last
        composer.wait_for(state="visible", timeout=30000)
        composer.click()
        page.keyboard.insert_text(PROMPT)
        time.sleep(1.5)
        typed = composer.inner_text()
        info["typed_chars"] = len(typed)
        if "正式评审任务" not in typed:
            # 焦点可能丢失，重试一次
            composer.click()
            page.keyboard.press("Meta+A")
            page.keyboard.press("Backspace")
            page.keyboard.insert_text(PROMPT)
            time.sleep(1.5)
            typed = composer.inner_text()
            info["typed_chars_retry"] = len(typed)
        if "正式评审任务" not in typed:
            print(json.dumps({**info, "ok": False, "error": "输入未成功写入"}, ensure_ascii=False, indent=2))
            return 6
        page.keyboard.press("Enter")
        time.sleep(3)

        # 确认已发送：输入框被清空
        remaining = composer.inner_text().strip()
        info["sent"] = remaining == "" or remaining == "\n"
        if not info["sent"]:
            print(json.dumps({**info, "ok": False, "error": "消息未发送，输入框仍有内容"}, ensure_ascii=False, indent=2))
            return 4

        print(json.dumps({**info, "status": "waiting_reply"}, ensure_ascii=False), flush=True)
        reply = wait_for_reply(page, before, args.timeout)
        if not reply:
            print(json.dumps({**info, "ok": False, "error": "等待超时，未获取到回复"}, ensure_ascii=False, indent=2))
            return 5

        DOCS.mkdir(parents=True, exist_ok=True)
        stamp = dt.date.today().isoformat()
        out = DOCS / f"ChatGPT评审意见-{stamp}.md"
        transcript = DOCS / f"ChatGPT评审会话记录-{stamp}.txt"
        header = f"# ChatGPT 评审意见（{stamp}）\n\n> 提交时间：{info['time']}\n> 会话：{info['title']}\n> 来源：ChatGPT 桌面端，只读评审\n\n---\n\n"
        out.write_text(header + reply + "\n", encoding="utf-8")
        transcript.write_text(page_text(page), encoding="utf-8")
        print(json.dumps({**info, "ok": True, "reply_chars": len(reply), "file": str(out)}, ensure_ascii=False, indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())
