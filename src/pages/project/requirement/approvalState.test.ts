import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/http";
import type { RequirementApproval } from "@/api/types";
import { ApprovalController, approvalCapabilities, approvalStatusLabel, type ApprovalClient } from "./approvalState";

function approval(status: RequirementApproval["status"] = "未提交"): RequirementApproval {
  return { id: null, requirementId: "R1", status, round: status === "未提交" ? 0 : 1, submittedBy: "", submittedAt: "", decidedBy: "", decidedAt: "", decisionComment: "", events: [] };
}
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>(done => { resolve = done; });
  return { promise, resolve };
}
function client(): ApprovalClient {
  return { get: vi.fn().mockResolvedValue(approval()), submit: vi.fn().mockResolvedValue(approval("待评审")),
    comment: vi.fn().mockResolvedValue(approval()), decide: vi.fn().mockResolvedValue(approval("通过")) };
}

describe("人工评审提交状态", () => {
  it("状态读取失败不显示未提交且不发写请求，可明确重试", async () => {
    const api = client(); vi.mocked(api.get).mockRejectedValueOnce(new ApiError("Not Found", 404));
    const controller = new ApprovalController(api, "R1");
    await controller.load();
    expect(controller.snapshot().approval).toBeNull();
    expect(controller.snapshot().loadError).toContain("后端已更新");
    expect(approvalCapabilities(controller.snapshot(), true, true).submit).toBe(false);
    expect(await controller.run("submit")).toBe(false);
    expect(api.submit).not.toHaveBeenCalled();
    await controller.load();
    expect(approvalCapabilities(controller.snapshot(), true, false).submit).toBe(true);
  });
  it("成功提交只进入待评审，清空已提交意见并更新同一状态", async () => {
    const api = client(), controller = new ApprovalController(api, "R1");
    await controller.load(); controller.setComment("提交说明");
    expect(await controller.run("submit")).toBe(true);
    expect(api.submit).toHaveBeenCalledWith("提交说明");
    expect(controller.snapshot().approval?.status).toBe("待评审");
    expect(controller.snapshot().comment).toBe("");
  });
  it("提交说明允许空字符串", async () => {
    const api = client(), controller = new ApprovalController(api, "R1");
    await controller.load(); await controller.run("submit");
    expect(api.submit).toHaveBeenCalledWith("");
  });
  it("重复点击互斥，操作中不覆盖输入", async () => {
    const api = client(), pending = deferred<RequirementApproval>();
    vi.mocked(api.submit).mockReturnValue(pending.promise);
    const controller = new ApprovalController(api, "R1");
    await controller.load(); controller.setComment("第一份意见");
    const first = controller.run("submit");
    controller.setComment("不应在提交期间写入");
    expect(await controller.run("submit")).toBe(false);
    expect(await controller.run("comment")).toBe(false);
    expect(api.submit).toHaveBeenCalledTimes(1);
    expect(controller.snapshot().comment).toBe("第一份意见");
    pending.resolve(approval("待评审")); await first;
    expect(controller.snapshot().working).toBe("");
  });
  it("失败保留意见与inline错误，不自动重发", async () => {
    const api = client(); vi.mocked(api.submit).mockRejectedValue(new ApiError("Internal error", 500));
    const controller = new ApprovalController(api, "R1");
    await controller.load(); controller.setComment("必须保留的意见");
    expect(await controller.run("submit")).toBe(false);
    expect(controller.snapshot().comment).toBe("必须保留的意见");
    expect(controller.snapshot().actionError).toContain("评审服务异常");
    expect(api.submit).toHaveBeenCalledTimes(1);
  });
  it("409只刷新真实状态，不重复提交、不清空意见", async () => {
    const api = client(); vi.mocked(api.submit).mockRejectedValue(new ApiError("已在待评审", 409));
    vi.mocked(api.get).mockResolvedValueOnce(approval()).mockResolvedValueOnce(approval("待评审"));
    const controller = new ApprovalController(api, "R1");
    await controller.load(); controller.setComment("保留的说明"); await controller.run("submit");
    expect(controller.snapshot().approval?.status).toBe("待评审");
    expect(controller.snapshot().comment).toBe("保留的说明");
    expect(api.get).toHaveBeenCalledTimes(2); expect(api.submit).toHaveBeenCalledTimes(1);
  });
  it("卸载后的旧响应无效，新需求状态不受影响", async () => {
    const api = client(), pending = deferred<RequirementApproval>();
    vi.mocked(api.get).mockReturnValue(pending.promise);
    const old = new ApprovalController(api, "R1");
    const loading = old.load(); old.dispose(); pending.resolve(approval("通过")); await loading;
    expect(old.snapshot().approval).toBeNull();
  });
  it("错误需求身份不能写入当前状态", async () => {
    const api = client(); vi.mocked(api.get).mockResolvedValue({ ...approval(), requirementId: "R2" });
    const controller = new ApprovalController(api, "R1"); await controller.load();
    expect(controller.snapshot().loadError).toContain("不一致");
    expect(controller.snapshot().approval).toBeNull();
  });
  it("保存意见与提交结论分别调用接口并即时反映状态", async () => {
    const api = client(), pending = approval("待评审");
    vi.mocked(api.get).mockResolvedValue(pending);
    const commented: RequirementApproval = { ...pending, events: [{ id: "E1", round: 1, action: "评审意见", content: "已核对", actor: "评审者", fromStatus: "待评审", toStatus: "待评审", createdAt: "" }] };
    vi.mocked(api.comment).mockResolvedValue(commented);
    const controller = new ApprovalController(api, "R1"); await controller.load();
    controller.setComment("已核对"); await controller.run("comment");
    expect(api.decide).not.toHaveBeenCalled();
    expect(approvalStatusLabel(controller.snapshot().approval!)).toBe("意见已记录 · 待给出结论");
    controller.setComment("符合预期"); await controller.run("通过");
    expect(api.decide).toHaveBeenCalledWith("通过", "符合预期");
    expect(approvalStatusLabel(controller.snapshot().approval!)).toBe("评审通过");
    expect(approvalStatusLabel({ ...commented, round: 2 })).toBe("待给出评审结论");
  });
  it("权限能力保持分离", async () => {
    const controller = new ApprovalController(client(), "R1"); await controller.load();
    controller.setComment("评论");
    expect(approvalCapabilities(controller.snapshot(), false, true)).toEqual({ submit: false, decide: false, comment: true });
  });
});
