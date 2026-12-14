import { useMemo, useState } from "react";
import { requirementsApi } from "@/api";
import type { RequirementApproval } from "@/api/types";
import { Btn, Card, Tag, Textarea } from "@/components/ui";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";

function eventSummary(event: RequirementApproval["events"][number]) {
  if (event.fromStatus === event.toStatus) return event.action;
  return `${event.fromStatus} → ${event.toStatus}`;
}

/** 人工评审卡片：审批状态与 AI 质量评估完全独立。 */
export function RequirementApprovalCard({ requirementId, onChanged }: { requirementId: string; onChanged?: () => void }) {
  const { toast, isAdmin, projectRole } = useApp();
  const { data: approval, setData: setApproval, loading } = useAsync<RequirementApproval | null>(
    () => requirementsApi.approval(requirementId).catch(() => null),
    [requirementId],
    null,
  );
  const [comment, setComment] = useState("");
  const [working, setWorking] = useState<"submit" | "comment" | "通过" | "驳回" | "">("");

  const canSubmit = isAdmin || projectRole === "管理员" || projectRole === "开发者";
  const canDecide = isAdmin || projectRole === "管理员" || projectRole === "评审者";
  const status = approval?.status ?? "未提交";
  const events = useMemo(() => [...(approval?.events ?? [])].reverse(), [approval?.events]);

  const run = async (
    action: "submit" | "comment" | "通过" | "驳回",
    request: () => Promise<RequirementApproval>,
  ) => {
    setWorking(action);
    try {
      const next = await request();
      setApproval(next);
      onChanged?.();
      setComment("");
      toast(action === "comment" ? "评审意见已记录" : `人工评审已${action === "submit" ? "提交" : action}`);
    } catch (error) {
      toast(error instanceof Error ? error.message : "操作失败");
    } finally {
      setWorking("");
    }
  };

  const decide = (action: "通过" | "驳回") => {
    if (action === "驳回" && !comment.trim()) {
      toast("驳回需求时必须填写原因");
      return;
    }
    void run(action, () => requirementsApi.decideApproval(requirementId, action, comment));
  };

  return (
    <Card
      className="h-fit"
      title="人工需求评审"
      extra={<Tag t={status} />}
    >
      {loading ? (
        <div className="py-5 text-center text-[11px] text-ink-400">加载中…</div>
      ) : (
        <div className="space-y-3">
          <div className="rounded-lg border border-ink-100 bg-ink-50/60 p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[11px] font-medium text-ink-700">
                {approval?.round ? `第 ${approval.round} 轮` : "尚未提交"}
              </span>
              {approval?.submittedAt && (
                <span className="text-[9px] text-ink-400">{approval.submittedAt}</span>
              )}
            </div>
            <div className="mt-1 text-[10px] leading-4 text-ink-500">
              {status === "未提交" && "由开发者提交后，评审者或管理员给出人工结论。"}
              {status === "待评审" && `等待评审结论${approval?.submittedBy ? ` · 提交人 ${approval.submittedBy}` : ""}`}
              {status === "通过" && `已由 ${approval?.decidedBy || "评审人"} 通过`}
              {status === "驳回" && `已由 ${approval?.decidedBy || "评审人"} 驳回，可整改后重新提交`}
            </div>
            {approval?.decisionComment && (
              <div className="mt-2 border-t border-ink-100 pt-2 text-[10px] leading-4 text-ink-600">
                {approval.decisionComment}
              </div>
            )}
          </div>

          <Textarea
            aria-label="人工评审意见"
            className="min-h-20 w-full resize-y text-[11px] leading-4"
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder={status === "待评审" && canDecide ? "填写评审意见；驳回时必填" : "补充评审意见或提交说明"}
          />

          <div className="flex flex-wrap gap-2">
            {canSubmit && (status === "未提交" || status === "驳回") && (
              <Btn
                size="sm"
                loading={working === "submit"}
                onClick={() => void run("submit", () => requirementsApi.submitApproval(requirementId, comment))}
              >
                {status === "驳回" ? "重新提交" : "提交评审"}
              </Btn>
            )}
            {canDecide && status === "待评审" && (
              <>
                <Btn size="sm" loading={working === "通过"} onClick={() => decide("通过")}>通过</Btn>
                <Btn v="danger" size="sm" loading={working === "驳回"} onClick={() => decide("驳回")}>驳回</Btn>
              </>
            )}
            <Btn
              v="secondary"
              size="sm"
              disabled={!comment.trim()}
              loading={working === "comment"}
              onClick={() => void run("comment", () => requirementsApi.commentApproval(requirementId, comment))}
            >
              发表评论
            </Btn>
          </div>

          <div className="border-t border-ink-100 pt-3">
            <div className="mb-2 text-[11px] font-medium text-ink-700">评审时间线</div>
            {events.length === 0 ? (
              <div className="text-[10px] text-ink-400">暂无人工评审记录</div>
            ) : (
              <div className="space-y-2.5">
                {events.map((event) => (
                  <div key={event.id} className="relative pl-3 before:absolute before:left-0 before:top-1.5 before:h-1.5 before:w-1.5 before:rounded-full before:bg-ink-300">
                    <div className="flex items-start justify-between gap-2">
                      <span className="text-[10px] font-medium text-ink-700">{eventSummary(event)}</span>
                      <span className="shrink-0 text-[9px] text-ink-400">{event.createdAt}</span>
                    </div>
                    <div className="mt-0.5 text-[9px] text-ink-400">第 {event.round || 0} 轮 · {event.actor}</div>
                    {event.content && <div className="mt-1 text-[10px] leading-4 text-ink-500">{event.content}</div>}
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="border-t border-ink-100 pt-2 text-[9px] leading-4 text-ink-400">
            本卡片记录人工审批；上方“质量评估”由 AI 自动检查，两者互不替代。
          </div>
        </div>
      )}
    </Card>
  );
}
