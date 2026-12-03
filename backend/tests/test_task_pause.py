"""任务暂停（协作式中断）单元测试：取消标志 + 批量评估检查点。"""
from __future__ import annotations

from app import task_runner


def test_cancel_flag_lifecycle():
    tid = "T-pause-test-flag"
    task_runner.clear_cancel(tid)
    assert task_runner.is_cancelled(tid) is False
    task_runner.request_cancel(tid)
    assert task_runner.is_cancelled(tid) is True
    task_runner.clear_cancel(tid)
    assert task_runner.is_cancelled(tid) is False


def test_report_raises_task_cancelled_after_request(monkeypatch):
    """执行器下一次 report 时应抛 TaskCancelled，由 runner 标记已暂停。"""
    import app.task_runner as tr

    tid = "T-pause-test-report"
    tr.clear_cancel(tid)

    captured = {}
    fake_task = {"id": tid, "projectId": "P-test"}

    # 用一个最小 executor：第一次 report 正常请求暂停，第二次应抛异常
    def executor(task, report):
        captured["first"] = "ok"
        report(20)  # 此时尚未取消
        tr.request_cancel(tid)
        try:
            report(40)  # 应抛 TaskCancelled
        except tr.TaskCancelled:
            captured["cancelled"] = True
            raise
        return "unreachable"

    tr.EXECUTORS["_pause_probe"] = executor
    try:
        # 直接调用 executor 验证 report 检查点（runner 的捕获由集成测试覆盖）
        def report(progress, message=None, runtime=None):
            if tr.is_cancelled(tid):
                raise tr.TaskCancelled("用户请求暂停")

        try:
            tr.EXECUTORS["_pause_probe"](fake_task, report)
        except tr.TaskCancelled:
            captured["cancelled"] = True
        assert captured.get("first") == "ok"
        assert captured.get("cancelled") is True
    finally:
        tr.EXECUTORS.pop("_pause_probe", None)
        tr.clear_cancel(tid)


def test_evaluate_requirements_skips_when_stopped(monkeypatch):
    """should_stop 为 True 时，批量评估不调用模型，条目记为 skipped。"""
    from app import requirement_review as rr

    items = [("R-1", "需求一", "足够长的需求正文用于评估测试" * 3),
             ("R-2", "需求二", "足够长的需求正文用于评估测试" * 3)]

    calls = {"n": 0}

    def fake_evaluate(title, text):
        calls["n"] += 1
        return {"score": 80, "issues": [], "summary": "ok", "dimensions": {}}

    monkeypatch.setattr(rr, "evaluate_requirement", fake_evaluate)
    monkeypatch.setattr(rr, "save_review", lambda *a, **k: {"id": "rv", "result": {}})

    result = rr.evaluate_requirements(items, "P-test", should_stop=lambda: True)
    assert result["total"] == 2
    assert all(r["status"] == "skipped" for r in result["results"])
    assert calls["n"] == 0  # 模型一次都没调用
