"""Legacy host Python execution is closed; use the reviewed Runtime runner."""
from typing import Any

class PytestPlugin:
    key = "pytest"
    label = "pytest 脚本执行"
    framework = "pytest"
    desc = "宿主脚本执行已关闭，请使用质量工作台的审批与隔离执行"
    case_types = ("pytest", "unit")

    def available(self) -> bool:
        return False

    def supports(self, case: dict[str, Any]) -> bool:
        return case.get("caseType") in self.case_types

    def run(self, case: dict[str, Any], **ctx: Any) -> dict[str, Any]:
        return {"verdict": "无法执行", "detail": self.desc, "executionVerified": False}

PLUGIN = PytestPlugin()
