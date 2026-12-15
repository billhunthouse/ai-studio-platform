// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import type { CommerceDemo } from "@/api/quality";
import type { QualityProps } from "./shared";
import { QualityBusiness } from "./QualityBusiness";

const result: CommerceDemo = {
  mode: "local-synthetic", realPayment: false,
  score: { score: 85, grade: "良好", verdict: "通过", label: "本地规则初评分，不是业务验收通过率", formula: "加权",
    dimensions: [{ name: "需求完整性", weight: 30, score: 100, deferredRules: ["边界与异常"] }],
    calibration: { weightsTotal: 100, evaluatedWeights: 100, method: "专家样本标定", checks: [] } },
  cases: [
    { id: "TC-001", type: "正向", kind: "功能", source: "ORDER-CREATE", method: "test-case-generation", expected: "订单为待支付且金额准确", execution: "not_run" },
    { id: "TC-002", type: "负向", kind: "流程", source: "PAY-FAILURE-FLOW", method: "negative-test-generation", expected: "订单保持待支付且不记账", execution: "not_run" },
    { id: "TC-003", type: "正向", kind: "API", source: "API-ORDER-PAY", method: "boundary-value-analysis", expected: "支付受理成功", execution: "not_run" },
  ],
  execution: { passed: false, summary: "1 项失败", injectedFault: "支付回调漏写订单状态",
    order: { id: "ORD-SYNTH-001", amount: "128.50", status: "PENDING", ledger_entries: 1 },
    checks: [{ id: "PAY-CALLBACK", passed: false, error: "AssertionError: expected PAID, actual PENDING" }] },
  draft: { id: "DFT-1", title: "订单状态未同步", status: "待确认" },
  analysis: { classification: { candidates: ["断言"] }, rootCause: "unconfirmed", nextEvidence: "最小变更实验" },
  codeImpact: { status: "not_run", entry: "trace/impact", note: "真实代码差异需要单独分析" },
  runIds: ["QR-1", "QR-2", "QR-3", "QR-4", "QR-5"], note: "已生成待确认草稿",
};

function props(): QualityProps {
  return { pid: "ecommerce", workspace: { appUrl: "", canEdit: true, canReview: true, runs: [], evidence: [] },
    catalog: { agents: {}, outputSchema: {}, evidenceTypes: {}, skills: ["requirements-review", "impact-case-generation", "automation-lifecycle", "defect-draft", "defect-intelligence"].map(id => ({ id })) } as unknown as QualityProps["catalog"],
    api: { commerceDemo: vi.fn().mockResolvedValue(result) } as unknown as QualityProps["api"], refresh: vi.fn().mockResolvedValue(undefined) };
}

describe("业务闭环展示", () => {
  beforeEach(cleanup);
  it("分别展示初评分、三类用例入口、失败证据和待确认草稿", async () => {
    const input = props();
    render(<MemoryRouter><QualityBusiness {...input} /></MemoryRouter>);
    expect(screen.getAllByText("已注册")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "运行合成场景" }));
    await waitFor(() => expect(screen.getByText("85 / 100")).toBeTruthy());
    expect(screen.getByText("需求完整性")).toBeTruthy();
    expect(screen.getByText("待补 1 项")).toBeTruthy();
    const distribution = screen.getByText(/用例分布/);
    expect(distribution.textContent).toContain("功能 1");
    expect(distribution.textContent).toContain("流程 1");
    expect(distribution.textContent).toContain("API 1");
    expect(distribution.textContent).toContain("分析 0");
    expect(screen.getByText("类别")).toBeTruthy();
    expect(screen.getByText("方法")).toBeTruthy();
    expect(screen.getByText("AssertionError: expected PAID, actual PENDING")).toBeTruthy();
    expect(screen.getByText("DFT-1 · 订单状态未同步")).toBeTruthy();
    expect(screen.getByText("未确认，需最小变更复现实验")).toBeTruthy();
    expect(input.refresh).toHaveBeenCalled();
  });

  it("运行失败时展示错误且不展示成功结果", async () => {
    const input = props();
    input.api.commerceDemo = vi.fn().mockRejectedValue(new Error("数据库不可用"));
    render(<MemoryRouter><QualityBusiness {...input} /></MemoryRouter>);
    fireEvent.click(screen.getByRole("button", { name: "运行合成场景" }));
    expect((await screen.findByRole("alert")).textContent).toContain("数据库不可用");
    expect(screen.queryByText("85 / 100")).toBeNull();
  });
});
