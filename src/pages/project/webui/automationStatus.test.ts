import { describe, expect, it } from "vitest";
import { automationStatus, automationUsage, automationVerdict, isAutomationTerminal, tokenCount } from "./automationStatus";

describe("资产驱动自动化状态展示", () => {
  it.each(["FAIL", "INCONCLUSIVE", "BLOCKED"])("completed + %s 不能显示通过", finalStatus => {
    const result = automationStatus({ status: "completed", output: { finalStatus } });
    expect(result.lifecycle.tone).toBe("gray");
    expect(result.lifecycle.label).toContain("非测试结论");
    expect(result.verdict.tone).not.toBe("green");
    expect(result.verdict.label).toContain(finalStatus);
  });

  it("仅 output.finalStatus PASS 为绿色，流程状态仍不表示通过", () => {
    const result = automationStatus({ status: "completed", output: { finalStatus: "PASS" } });
    expect(result.verdict).toEqual({ label: "PASS · 通过", tone: "green" });
    expect(result.lifecycle.tone).toBe("gray");
  });

  it("completed 缺少独立结论，不借用旧 verdict/passRate 推断通过", () => {
    const result = automationStatus({ status: "completed", output: { verdict: "pass", passRate: 100 } });
    expect(result.verdict.label).toContain("结论缺失");
    expect(result.verdict.tone).toBe("amber");
  });

  it.each([undefined, null, "", "passed", "pass", "UNKNOWN", true, 1])("缺失或未知 verdict %s 均不能变绿", value => {
    expect(automationVerdict(value).tone).not.toBe("green");
    expect(automationVerdict(value).label).toContain("不可视为通过");
  });

  it.each(["queued", "running", "waiting_approval", "failed", "cancelled", "rejected", "unknown"])("流程 %s 本身不提供 PASS", status => {
    const result = automationStatus({ status, output: {} });
    expect(result.lifecycle.tone).not.toBe("green");
    expect(result.verdict.tone).not.toBe("green");
  });

  it("完成/失败/取消/驳回结束轮询，等待审批继续观察", () => {
    for (const status of ["completed", "failed", "cancelled", "rejected"]) expect(isAutomationTerminal(status)).toBe(true);
    for (const status of ["queued", "running", "waiting_approval"]) expect(isAutomationTerminal(status)).toBe(false);
  });
});

describe("Token 未知不能显示为 0", () => {
  it.each([undefined, null, "unknown", "0", -1, NaN, Infinity, 1.5])("无效用量 %s 显式为未知", value => {
    expect(tokenCount(value)).toBe("未知");
    expect(tokenCount(value)).not.toBe("0");
  });

  it("仅真实数字零保留 0", () => {
    expect(tokenCount(0)).toBe("0");
    expect(automationUsage({ calls: 0, inputTokens: 0, outputTokens: 0 })).toBe("Token 输入 0 / 输出 0 / 合计 0 · 模型调用 0");
  });

  it.each([undefined, null, {}])("缺失 usage 不被补零", usage => {
    expect(automationUsage(usage)).toBe("Token 输入 未知 / 输出 未知 / 合计 未知 · 模型调用 未知");
  });

  it("部分未知时保留真实值，但总量仍未知", () => {
    expect(automationUsage({ inputTokens: 42, outputTokens: null, calls: 1 })).toBe("Token 输入 42 / 输出 未知 / 合计 未知 · 模型调用 1");
  });

  it("只有完整真实计量才可求和", () => {
    expect(automationUsage({ inputTokens: 42, outputTokens: 8, calls: 1 })).toContain("合计 50");
  });
});
