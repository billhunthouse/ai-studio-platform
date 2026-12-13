import { ApiError } from "@/api/http";
import type { RequirementApproval } from "@/api/types";

export type ApprovalAction = "submit" | "comment" | "通过" | "驳回";
export type ApprovalClient = {
  get: () => Promise<RequirementApproval>;
  submit: (comment: string) => Promise<RequirementApproval>;
  comment: (comment: string) => Promise<RequirementApproval>;
  decide: (action: "通过" | "驳回", comment: string) => Promise<RequirementApproval>;
};
export type ApprovalState = {
  approval: RequirementApproval | null; loading: boolean; loadError: string;
  actionError: string; working: ApprovalAction | ""; comment: string;
};

export function approvalError(error: unknown): string {
  if (error instanceof ApiError && error.status === 404) return "评审接口或需求不可用，请确认后端已更新，并检查当前项目与需求。";
  if (error instanceof ApiError && error.status >= 500) return "评审服务异常，请检查服务日志与数据库就绪状态，再重试加载。";
  return error instanceof Error ? error.message : "评审操作失败";
}

export function approvalStatusLabel(approval: RequirementApproval): string {
  if (approval.status === "待评审") {
    const commented = approval.events.some(event => event.round === approval.round && event.action === "评审意见");
    return commented ? "意见已记录 · 待给出结论" : "待给出评审结论";
  }
  return { 未提交: "待送审", 通过: "评审通过", 驳回: "评审驳回" }[approval.status];
}

export function approvalCapabilities(state: ApprovalState, canSubmit: boolean, canDecide: boolean) {
  const ready = !!state.approval && !state.loading && !state.loadError && !state.working;
  const status = state.approval?.status;
  return {
    submit: ready && canSubmit && (status === "未提交" || status === "驳回"),
    decide: ready && canDecide && status === "待评审",
    comment: ready && !!state.comment.trim(),
  };
}

/** Each detail scope owns its state and invalidates requests on unmount. */
export class ApprovalController {
  private state: ApprovalState = { approval: null, loading: true, loadError: "", actionError: "", working: "", comment: "" };
  private listeners = new Set<() => void>();
  private active = true;
  private generation = 0;
  constructor(private client: ApprovalClient, private requirementId: string) {}
  snapshot = () => this.state;
  subscribe = (listener: () => void) => { this.listeners.add(listener); return () => { this.listeners.delete(listener); }; };
  private update(patch: Partial<ApprovalState>) {
    this.state = { ...this.state, ...patch };
    this.listeners.forEach(listener => listener());
  }
  private valid(value: RequirementApproval) {
    if (value.requirementId !== this.requirementId) throw new Error("评审响应与当前需求不一致，已停止采用结果");
    return value;
  }
  activate() { this.active = true; }
  dispose() { this.active = false; this.generation++; }
  setComment = (comment: string) => { if (this.active && !this.state.working) this.update({ comment }); };
  load = async () => {
    if (!this.active || this.state.working) return;
    const token = ++this.generation;
    this.update({ loading: true, loadError: "" });
    try {
      const approval = this.valid(await this.client.get());
      if (this.active && token === this.generation) this.update({ approval, loading: false, loadError: "" });
    } catch (error) {
      if (this.active && token === this.generation) this.update({ loading: false, loadError: approvalError(error) });
    }
  };
  run = async (action: ApprovalAction) => {
    if (!this.active || this.state.loading || this.state.loadError || this.state.working || !this.state.approval) return false;
    if ((action === "comment" || action === "驳回") && !this.state.comment.trim()) {
      this.update({ actionError: action === "驳回" ? "驳回需求时必须填写原因" : "评审意见不能为空" });
      return false;
    }
    const token = ++this.generation;
    const comment = this.state.comment;
    this.update({ working: action, actionError: "" });
    try {
      const result = action === "submit" ? await this.client.submit(comment)
        : action === "comment" ? await this.client.comment(comment) : await this.client.decide(action, comment);
      const approval = this.valid(result);
      if (!this.active || token !== this.generation) return false;
      this.update({ approval, comment: "", actionError: "" });
      return true;
    } catch (error) {
      if (!this.active || token !== this.generation) return false;
      this.update({ actionError: approvalError(error) });
      if (error instanceof ApiError && error.status === 409) {
        try {
          const approval = this.valid(await this.client.get());
          if (this.active && token === this.generation) this.update({ approval, loadError: "" });
        } catch (refreshError) {
          if (this.active && token === this.generation) this.update({ loadError: approvalError(refreshError) });
        }
      }
      return false;
    } finally {
      if (this.active && token === this.generation) this.update({ working: "" });
    }
  };
}
