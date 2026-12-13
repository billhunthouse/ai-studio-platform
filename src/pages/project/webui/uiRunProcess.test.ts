import { describe, expect, it } from "vitest";
import type { UiRunProcess } from "@/api/types";
import { assertUiRunIdentity, uiRunActive, uiRunLabel, uiRunProgress, uiRunVerdict, uiStepLabel } from "./uiRunProcess";

function run(fields: Partial<UiRunProcess> = {}): UiRunProcess {
  return { jobId: "T-1", runId: "UR-1", projectId: "p", caseId: "TC-1", caseTitle: "Read-only test",
    idempotencyKey: "key-1", status: "queued", stage: "queued", total: 4, completed: 0, currentStep: 0,
    steps: [], stepShots: [], logs: [], error: "", startedAt: "", result: null, ...fields };
}

describe("单条 UI 真实执行过程", () => {
  it("提交和排队立即有明确状态，不伪造步骤进度", () => {
    expect(uiRunLabel(null, true)).toContain("等待启动确认");
    expect(uiRunLabel(run())).toBe("等待执行槽位");
    expect(uiRunProgress(run())).toBe(0);
    expect(uiRunVerdict(run()).tone).not.toBe("green");
  });
  it("区分浏览器启动、当前步骤和证据收尾", () => {
    expect(uiRunLabel(run({ status: "running", stage: "browser_start" }))).toContain("启动浏览器");
    expect(uiRunLabel(run({ status: "running", stage: "step_start", currentStep: 2 }))).toContain("第 2 步");
    expect(uiRunLabel(run({ status: "running", stage: "finalizing", completed: 4 }))).toContain("保存截图与录屏");
  });
  it("百分比只看实际完成步数，不代表通过", () => {
    expect(uiRunProgress(run({ completed: 1 }))).toBe(25);
    expect(uiRunProgress(run({ completed: 9 }))).toBe(100);
    expect(uiRunProgress(run({ total: 0 }))).toBe(0);
    expect(uiRunVerdict(run({ status: "completed", completed: 4 })).tone).toBe("amber");
  });
  it.each(["失败", "部分可执行", "unknown"])("流程 completed 不会把 %s 变为通过", verdict => {
    const state = run({ status: "completed", completed: 4, result: { verdict } as UiRunProcess["result"] });
    expect(uiRunActive(state)).toBe(false);
    expect(uiRunVerdict(state).tone).not.toBe("green");
  });
  it("仅完整终态中的执行器通过显示通过，未完成或中断时不借用旧结果", () => {
    const result = { verdict: "通过" } as UiRunProcess["result"];
    expect(uiRunVerdict(run({ status: "completed", result })).tone).toBe("green");
    for (const status of ["queued", "running", "failed", "cancelled"] as const) {
      expect(uiRunVerdict(run({ status, result })).tone).not.toBe("green");
    }
  });
  it.each(["pending", "running", "blocked", "failed", "not_run"] as const)("步骤 %s 不是通过", status => {
    expect(uiStepLabel(status).tone).not.toBe("green");
  });
  it("未执行步骤明确显示未执行", () => {
    expect(uiStepLabel("not_run")).toEqual({ label: "未执行", tone: "gray" });
  });
  it("项目、用例和任务身份不一致时拒绝采用结果", () => {
    expect(() => assertUiRunIdentity(run(), "p", "TC-1", "T-1")).not.toThrow();
    expect(() => assertUiRunIdentity(run(), "other", "TC-1")).toThrow("不一致");
    expect(() => assertUiRunIdentity(run(), "p", "TC-2")).toThrow("不一致");
    expect(() => assertUiRunIdentity(run(), "p", "TC-1", "T-2")).toThrow("不一致");
  });
});
