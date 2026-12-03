import { useState } from "react";
import { requirementsApi } from "@/api";
import type { RequirementReview } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Icon, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

const SEVERITY_META: Record<string, { label: string; color: "red" | "amber" | "blue" | "gray"; order: number }> = {
  blocker: { label: "阻断", color: "red", order: 0 },
  major: { label: "中危", color: "amber", order: 1 },
  minor: { label: "低危", color: "blue", order: 2 },
  suggestion: { label: "建议", color: "gray", order: 3 },
};

function gradeColor(score: number): "green" | "amber" | "red" {
  if (score >= 75) return "green";
  if (score >= 60) return "amber";
  return "red";
}

/** 需求质量评估卡片：综合分 + 4 维度打分 + 问题分级清单 + 重新评估。 */
export function ReviewCard({ requirementId, title }: { requirementId: string; title: string }) {
  const { toast } = useApp();
  const { data: review, setData, reload, loading } = useAsync<RequirementReview | null>(
    () => requirementsApi.reviewDetail(requirementId).catch(() => null),
    [requirementId],
    null,
  );
  const [reviewing, setReviewing] = useState(false);
  const [expanded, setExpanded] = useState(false);

  const runReview = async () => {
    setReviewing(true);
    try {
      await requirementsApi.review(requirementId);
      await reload();
      toast("质量评估已完成");
    } catch (e) {
      toast(e instanceof Error ? e.message : "评估失败");
    } finally {
      setReviewing(false);
    }
  };

  const result = review?.result;
  const dimensions = result?.dimensions ?? [];
  const issues = result?.issues ?? [];
  const stats = result?.stats ?? review?.stats;
  const sorted = [...issues].sort(
    (a, b) =>
      (SEVERITY_META[a.severity]?.order ?? 9) - (SEVERITY_META[b.severity]?.order ?? 9),
  );

  return (
    <Card
      className="h-fit"
      title="质量评估"
      extra={
        <Btn v="ghost" size="sm" loading={reviewing} onClick={runReview}>
          {!reviewing && <Icon name="activity" size={13} />}
          重新评估
        </Btn>
      }
    >
      {loading ? (
        <div className="py-6 text-center text-[11px] text-ink-400">加载中…</div>
      ) : !review ? (
        <div className="py-4 text-center">
          <div className="text-[11px] text-ink-500">该需求尚未评估</div>
          <div className="mt-1 text-[10px] text-ink-400">
            点击右上角「重新评估」由需求评审 Agent 打分
          </div>
        </div>
      ) : (
        <div>
          {/* 综合分 */}
          <div className="flex items-center gap-4">
            <div className="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-ink-50 ring-1 ring-inset ring-ink-100">
              <div className={cx("text-[26px] font-bold leading-none tabular-nums", review.score >= 75 ? "text-emerald-600" : review.score >= 60 ? "text-amber-600" : "text-red-600")}>
                {review.score}
              </div>
              <div className="mt-0.5 text-[9px] text-ink-400">综合分</div>
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <Tag t={review.grade} c={gradeColor(review.score)} />
                <Tag t={review.verdict} c={review.verdict === "通过" ? "green" : review.verdict === "有条件通过" ? "amber" : "red"} />
              </div>
              <div className="mt-1.5 text-[10px] text-ink-400">
                {stats
                  ? `问题 ${stats.total} 项 · 阻断 ${stats.blocker} · 中危 ${stats.major}`
                  : `问题 ${issues.length} 项`}
              </div>
              <div className="mt-0.5 text-[9px] text-ink-300">评估于 {review.reviewedAt}</div>
            </div>
          </div>

          {/* 4 维度打分 */}
          {dimensions.length > 0 && (
            <div className="mt-3 space-y-2 border-t border-ink-100 pt-3">
              {dimensions.map((dim) => (
                <div key={dim.key}>
                  <div className="mb-1 flex items-center justify-between text-[11px]">
                    <span className="text-ink-600">{dim.name}</span>
                    <span className={cx("tabular-nums", dim.score == null ? "text-ink-400" : "text-ink-700")}>
                      {dim.score == null ? (dim.status === "failed" ? "失败" : "—") : `${dim.score} 分`}
                    </span>
                  </div>
                  <div className="h-1.5 rounded-full bg-ink-100">
                    <div
                      className={cx(
                        "h-1.5 rounded-full transition-all",
                        dim.score == null
                          ? "bg-ink-200"
                          : dim.score >= 75
                            ? "bg-emerald-500"
                            : dim.score >= 60
                              ? "bg-amber-500"
                              : "bg-red-500",
                      )}
                      style={{ width: `${Math.max(0, Math.min(100, dim.score ?? 0))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* 问题清单 */}
          {sorted.length > 0 && (
            <div className="mt-3 border-t border-ink-100 pt-3">
              <button
                className="flex w-full items-center justify-between text-[11px] font-medium text-ink-600 hover:text-ink-800"
                onClick={() => setExpanded(!expanded)}
              >
                <span>问题清单（{sorted.length}）</span>
                <Icon name={expanded ? "chevron-down" : "chevron-right"} size={12} />
              </button>
              {expanded && (
                <div className="mt-2 max-h-72 space-y-2 overflow-y-auto pr-1">
                  {sorted.map((issue, idx) => {
                    const meta = SEVERITY_META[issue.severity] ?? SEVERITY_META.minor;
                    return (
                      <div key={idx} className="rounded-lg border border-ink-100 bg-ink-50/40 p-2.5">
                        <div className="flex items-center gap-1.5">
                          <Tag t={meta.label} c={meta.color} dot={false} />
                          <span className="text-[11px] font-medium text-ink-800">{issue.title}</span>
                        </div>
                        {issue.detail && (
                          <div className="mt-1 text-[10px] leading-4 text-ink-500">{issue.detail}</div>
                        )}
                        {issue.suggestion && (
                          <div className="mt-1 flex gap-1 text-[10px] leading-4">
                            <span className="shrink-0 text-brand-600">建议：</span>
                            <span className="text-ink-600">{issue.suggestion}</span>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
