// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RequirementEnrichDraft } from "@/api/requirements";
import { RequirementEnrichDraftModal } from "./RequirementEnrichDraftModal";

const draft: RequirementEnrichDraft = {
  requirementId: "REQ-1",
  suggestionsUsed: 1,
  knowledgeUsed: true,
  knowledge: [{
    kbId: "KB-1", kbName: "订单业务知识库", docId: "DOC-1", doc: "订单支付规则.md",
    chunkIndex: 1, content: "支付成功后订单状态必须更新为已支付。", score: 0.8,
  }],
  businessRules: [{ text: "支付成功后更新订单状态" }],
  acceptance: [{ given: "待支付订单", when: "支付回调成功", then: ["订单状态为已支付"] }],
};

describe("RequirementEnrichDraftModal", () => {
  afterEach(cleanup);

  it("展示关联知识库与草稿，编辑后确认才提交用户修改内容", () => {
    const onSave = vi.fn();
    render(<RequirementEnrichDraftModal open draft={draft} saving={false} onClose={vi.fn()} onSave={onSave} />);
    expect(screen.getByText("订单业务知识库")).toBeTruthy();
    expect(screen.getByText("订单支付规则.md")).toBeTruthy();
    expect(screen.getByText("生成内容仅为草稿，确认写入前不会修改需求文档。")).toBeTruthy();

    const rule = screen.getByLabelText("业务规则 1");
    fireEvent.change(rule, { target: { value: "人工修订后的业务规则" } });
    fireEvent.change(screen.getByLabelText("Then 1"), { target: { value: "订单状态为已支付\n记账一次" } });
    fireEvent.click(screen.getByRole("button", { name: "确认写入" }));

    expect(onSave).toHaveBeenCalledTimes(1);
    expect(onSave.mock.calls[0][0]).toEqual([{ text: "人工修订后的业务规则" }]);
    expect(onSave.mock.calls[0][1][0]).toMatchObject({
      given: "待支付订单", when: "支付回调成功", then: ["订单状态为已支付", "记账一次"],
    });
  });

  it("未命中知识库时明确提示，并可取消不保存", () => {
    const onSave = vi.fn();
    const onClose = vi.fn();
    render(<RequirementEnrichDraftModal
      open
      draft={{ ...draft, knowledgeUsed: false, knowledge: [] }}
      saving={false}
      onClose={onClose}
      onSave={onSave}
    />);
    expect(screen.getByText(/未检索到与当前需求业务相关的项目知识库要点/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(onClose).toHaveBeenCalled();
    expect(onSave).not.toHaveBeenCalled();
  });
});
