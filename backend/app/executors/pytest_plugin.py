"""pytest 执行插件（SPI 扩展示例）：用例携带 pytest 脚本时可直接执行。

证明 SPI 的可插拔性：业务用例 caseType=pytest（或用例带 script 字段）→
写入临时目录 → pytest 子进程执行 → 解析结果。环境变量注入目标环境 BASE_URL。
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

_TIMEOUT = 120


class PytestPlugin:
    key = "pytest"
    label = "pytest 脚本执行"
    framework = "pytest"
    desc = "用例携带 pytest 脚本（Python）时在隔离临时目录执行，BASE_URL 注入目标环境"
    case_types = ("pytest", "unit")

    def available(self) -> bool:
        try:
            import pytest  # noqa: F401
            return True
        except ImportError:
            return False

    def supports(self, case: dict[str, Any]) -> bool:
        return case.get("caseType") in ("pytest", "unit") and bool((case.get("script") or "").strip())

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        env = ctx.get("env")
        base_url = getattr(env, "base_url", "") if env else ""
        script = str(case.get("script") or "")
        with tempfile.TemporaryDirectory(prefix="aitp-pytest-") as tmp:
            test_file = Path(tmp) / "test_case.py"
            test_file.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "--tb=short", test_file.name],
                cwd=tmp, capture_output=True, text=True, timeout=_TIMEOUT,
                env={"PATH": "/usr/bin:/bin:/usr/local/bin", "BASE_URL": base_url,
                     "PYTHONDONTWRITEBYTECODE": "1"},
            )
        out = (proc.stdout or "") + "\n" + (proc.stderr or "")
        passed = re.search(r"(\d+) passed", out)
        failed = re.search(r"(\d+) failed", out)
        verdict = "通过" if proc.returncode == 0 else "失败"
        return {
            "verdict": verdict,
            "detail": out.strip().splitlines()[-1][:300] if out.strip() else f"exit={proc.returncode}",
            "output": out[-1500:],
            "passed": int(passed.group(1)) if passed else 0,
            "failed": int(failed.group(1)) if failed else 0,
        }


PLUGIN = PytestPlugin()
