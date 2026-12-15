import { describe, expect, it } from "vitest";
import type { AgentEvalRun } from "@/api/types";
import { evaluationVerdict, evaluationTone, metricValue } from "./agentEvaluationView";

function run(status: string, output: AgentEvalRun["output"] = {}): AgentEvalRun {
  return { id: "run", taskId: "task", projectId: "project", stage: "", status, output };
}
describe("独立测评结论", () => {
  it("运行完成不自动显示通过，缺失结论显示证据不足", () => {
    expect(evaluationVerdict(run("completed"))).toBe("inconclusive");
    expect(evaluationTone(evaluationVerdict(run("completed")))).toBe("amber");
    expect(evaluationVerdict(run("completed", { verdict: "fail" }))).toBe("fail");
  });
  it("任务错误优先于历史通过结论", () => {
    expect(evaluationVerdict(run("failed", { verdict: "pass" }))).toBe("failed");
    expect(evaluationVerdict(run("running", { verdict: "pass" }))).toBe("running");
  });
  it("未知指标不显示为零", () => {
    expect(metricValue(null)).toBe("未测得");
    expect(metricValue(undefined)).toBe("未测得");
    expect(metricValue(0)).toBe("0");
  });
});
