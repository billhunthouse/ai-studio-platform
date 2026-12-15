import { useMemo } from "react";
import type { RequirementApproval } from "@/api/types";
import { Btn, Card, Tag, Textarea } from "@/components/ui";
import { useApp } from "@/store/app";
import { approvalCapabilities, approvalStatusLabel, type ApprovalAction } from "./approvalState";
import type { useRequirementApproval } from "./useRequirementApproval";

function eventSummary(event: RequirementApproval["events"][number]) {
  if (event.fromStatus === event.toStatus) return event.action;
  return `${event.fromStatus} → ${event.toStatus}`;
}

/** 人工评审卡片：审批状态与 AI 质量评估完全独立。 */
export function RequirementApprovalCard({ pid, review }: { pid: string; review: ReturnType<typeof useRequirementApproval> }) {
  const { toast, isAdmin, projectRole, projectId } = useApp();
  const { state, controller } = review;
  const { approval, loading, loadError, actionError, comment, working } = state;
  const canSubmit = isAdmin || (projectId === pid && ["管理员", "开发者"].includes(projectRole));
  const canDecide = isAdmin || (projectId === pid && ["管理员", "评审者"].includes(projectRole));
  const status = loadError ? "加载失败" : loading ? "加载中" : approval?.status ?? "状态未知";
  const label = !loadError && !loading && approval ? approvalStatusLabel(approval) : status;
  const capabilities = approvalCapabilities(state, canSubmit, canDecide);
  const events = useMemo(() => [...(approval?.events ?? [])].reverse(), [approval?.events]);
  const run = async (action: ApprovalAction) => {
    if (action === "submit" && !capabilities.submit || action === "comment" && !capabilities.comment
      || (action === "通过" || action === "驳回") && !capabilities.decide) return;
    if (await controller.run(action)) toast(action === "comment" ? "意见已保存，尚未提交新的评审结论"
      : action === "submit" ? canDecide ? "已送审，请选择通过或驳回以完成评审" : "已送审，等待评审者给出结论"
      : `人工评审已完成：${action}`);
  };

  return <Card className="h-fit" title="人工需求评审" extra={<Tag t={label} c={status === "通过" ? "green" : status === "驳回" ? "red" : "amber"} />}>
    {loading ? <div className="py-5 text-center text-[11px] text-ink-400">加载中…</div> : <div className="space-y-3">
      {loadError && <div role="alert" className="space-y-2 rounded-lg border border-line bg-amber-50 p-3 text-xs text-amber-700"><p>{loadError}</p><Btn v="secondary" size="sm" disabled={!!working} onClick={() => void controller.load()}>重试加载评审</Btn></div>}
      {actionError && <p role="alert" className="rounded-lg border border-line bg-amber-50 p-3 text-xs text-amber-700">{actionError}</p>}
      {!loadError && approval && <div className="rounded-lg border border-ink-100 bg-ink-50/60 p-3">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium text-ink-700">{approval.round ? `第 ${approval.round} 轮` : "尚未送审"}</span>
          {approval.submittedAt && <span className="text-[9px] text-ink-400">{approval.submittedAt}</span>}
        </div>
        <div className="mt-1 text-[11px] leading-5 text-ink-500">
          {status === "未提交" && (canSubmit ? "先送交人工评审，再由评审者或管理员给出通过 / 驳回结论。" : "请由项目开发者或管理员先送交人工评审。")}
          {status === "待评审" && (canDecide ? "你可以在下方直接提交通过或驳回结论，完成本轮人工评审。" : "当前角色可以补充意见；通过或驳回需由项目评审者或管理员提交。")}
          {status === "通过" && `已由 ${approval.decidedBy || "评审人"} 通过`}
          {status === "驳回" && `已由 ${approval.decidedBy || "评审人"} 驳回，可整改后重新送审`}
        </div>
        {approval.decisionComment && <div className="mt-2 whitespace-pre-wrap border-t border-ink-100 pt-2 text-[11px] leading-5 text-ink-600">{approval.decisionComment}</div>}
      </div>}
      <Textarea aria-label="人工评审意见" className="min-h-20 w-full resize-y text-[11px] leading-4" value={comment}
        disabled={!!working || loading || !!loadError} onChange={event => controller.setComment(event.target.value)}
        placeholder={status === "待评审" && canDecide ? "填写结论说明，然后选择通过或驳回；驳回原因必填" : "填写送审说明或补充意见"} />
      <div className="flex flex-wrap gap-2">
        {canSubmit && (status === "未提交" || status === "驳回") && <Btn size="sm" loading={working === "submit"} disabled={!capabilities.submit} onClick={() => void run("submit")}>
          {status === "驳回" ? "整改后重新送审" : "送交人工评审"}
        </Btn>}
        {canDecide && status === "待评审" && <>
          <Btn size="sm" disabled={!capabilities.decide} loading={working === "通过"} onClick={() => void run("通过")}>完成评审：通过</Btn>
          <Btn v="danger" size="sm" disabled={!capabilities.decide} loading={working === "驳回"} onClick={() => void run("驳回")}>完成评审：驳回</Btn>
        </>}
        <Btn v="secondary" size="sm" disabled={!capabilities.comment} loading={working === "comment"} onClick={() => void run("comment")}>仅保存意见</Btn>
      </div>
      <p className="text-[11px] leading-5 text-ink-500">“仅保存意见”会记录讨论，审批状态保持不变；“完成评审”会保存当前意见并提交结论。</p>
      <div className="border-t border-ink-100 pt-3">
        <div className="mb-2 text-[11px] font-medium text-ink-700">评审时间线</div>
        {!events.length ? <div className="text-[10px] text-ink-400">暂无人工评审记录</div> : <div className="space-y-2.5">
          {events.map(event => <div key={event.id} className="relative pl-3 before:absolute before:left-0 before:top-1.5 before:h-1.5 before:w-1.5 before:rounded-full before:bg-ink-300">
            <div className="flex items-start justify-between gap-2"><span className="text-[10px] font-medium text-ink-700">{eventSummary(event)}</span><span className="shrink-0 text-[9px] text-ink-400">{event.createdAt}</span></div>
            <div className="mt-0.5 text-[9px] text-ink-400">第 {event.round || 0} 轮 · {event.actor}</div>
            {event.content && <div className="mt-1 text-[10px] leading-4 text-ink-500">{event.content}</div>}
          </div>)}
        </div>}
      </div>
      <div className="border-t border-ink-100 pt-2 text-[9px] leading-4 text-ink-400">本卡片记录人工审批；“质量评估”由 AI 自动检查，两者互不替代。</div>
    </div>}
  </Card>;
}
