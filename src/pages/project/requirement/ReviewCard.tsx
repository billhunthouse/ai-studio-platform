import { useMemo, useState } from "react";
import { requirementsApi } from "@/api";
import type { RequirementReview, ReviewIssue } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Icon, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { ReviewIssuesModal } from "./ReviewIssuesModal";

const SEVERITY_ORDER = ["blocker", "major", "minor", "suggestion"] as const;
const SEVERITY_META: Record<string, { label: string; color: "red" | "amber" | "blue" | "gray"; order: number }> = {
  blocker: { label: "阻断", color: "red", order: 0 },
  major: { label: "中危", color: "amber", order: 1 },
  minor: { label: "低危", color: "blue", order: 2 },
  suggestion: { label: "建议", color: "gray", order: 3 },
};
const SEVERITY_CHIP: Record<string, string> = {
  blocker: "bg-rose-50 text-rose-600",
  major: "bg-amber-50 text-amber-600",
  minor: "bg-brand-50 text-brand-600",
  suggestion: "bg-ink-100 text-ink-500",
};

function gradeColor(score: number): "green" | "amber" | "red" {
  if (score >= 75) return "green";
  if (score >= 60) return "amber";
  return "red";
}

/** 需求质量评估卡片：窄侧栏只放结论、维度概览与优先问题，全量问题交给宽屏弹窗。 */
export function ReviewCard({ requirementId, title, onEnriched }: {
  requirementId: string;
  title: string;
  onEnriched?: () => void;
}) {
  const { toast } = useApp();
  const { data: review, reload, loading } = useAsync<RequirementReview | null>(
    () => requirementsApi.reviewDetail(requirementId).catch(() => null),
    [requirementId],
    null,
  );
  const [reviewing, setReviewing] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [issuesOpen, setIssuesOpen] = useState(false);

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

  const enrich = async () => {
    if (!window.confirm("将基于本次评估的问题与建议，补全该需求的业务规则与验收标准（会调用模型并修改需求文档），确定继续？")) return;
    setEnriching(true);
    try {
      const res = await requirementsApi.enrich(requirementId);
      const applied = res.results?.[0];
      await reload();
      onEnriched?.();
      toast(applied?.status === "ok"
        ? `已补全业务规则 ${applied.businessRules ?? 0} 条、验收标准 ${applied.acceptance ?? 0} 条，建议重新评估`
        : "需求补全完成，建议重新评估");
    } catch (e) {
      toast(e instanceof Error ? e.message : "补全失败");
    } finally {
      setEnriching(false);
    }
  };

  const result = review?.result;
  const dimensions = result?.dimensions ?? [];
  const issues = result?.issues ?? [] as ReviewIssue[];
  const stats = result?.stats ?? review?.stats;
  const counts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const issue of issues) map[issue.severity] = (map[issue.severity] ?? 0) + 1;
    return map;
  }, [issues]);
  const sorted = useMemo(
    () => [...issues].sort((a, b) => (SEVERITY_META[a.severity]?.order ?? 9) - (SEVERITY_META[b.severity]?.order ?? 9)),
    [issues],
  );
  const preview = sorted.slice(0, 2);

  return (
    <Card
      className="h-fit"
      title="质量评估"
      extra={
        <Btn v="ghost" size="sm" loading={reviewing} onClick={() => void runReview()}>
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
          {/* 综合分：等级与结论去掉重复红色标签，结论用文字弱化 */}
          <div className="flex items-center gap-3">
            <div className="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-ink-50 ring-1 ring-inset ring-ink-100">
              <div className={cx("text-[26px] font-bold leading-none tabular-nums", gradeColor(review.score) === "green" ? "text-emerald-600" : gradeColor(review.score) === "amber" ? "text-amber-600" : "text-red-600")}>
                {review.score}
              </div>
              <div className="mt-0.5 text-[9px] text-ink-400">综合分</div>
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-1.5">
                <Tag t={review.grade} c={gradeColor(review.score)} />
                <span className={cx("text-[11px] font-medium", gradeColor(review.score) === "green" ? "text-emerald-600" : gradeColor(review.score) === "amber" ? "text-amber-600" : "text-red-600")}>
                  结论：{review.verdict}
                </span>
              </div>
              {issues.length > 0 && (
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {SEVERITY_ORDER.filter((key) => counts[key] > 0).map((key) => (
                    <button key={key} className={cx("rounded px-1.5 py-0.5 text-[10px]", SEVERITY_CHIP[key])}
                      onClick={() => setIssuesOpen(true)} title="查看该类问题">
                      {SEVERITY_META[key].label} {counts[key]}
                    </button>
                  ))}
                </div>
              )}
              <div className="mt-1 text-[9px] text-ink-300">评估于 {review.reviewedAt}</div>
            </div>
          </div>
          {stats && <div className="mt-1.5 text-[9px] text-ink-400">共 {stats.total} 项问题 · 可在问题清单中按维度筛选</div>}

          {/* 4 维度：补充 60 分合格线标记与维度说明 */}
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
                  <div className="relative h-1.5 rounded-full bg-ink-100" title={dim.summary || `${dim.name}：合格线 60 分`}>
                    <div className="absolute left-[60%] top-[-2px] h-[10px] w-px bg-ink-300" />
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
              <div className="text-[9px] text-ink-300">竖线为 60 分合格线，悬停查看维度说明</div>
            </div>
          )}

          {/* 问题清单：侧栏只展示最优先的两条，避免长文本撑爆窄栏 */}
          <div className="mt-3 border-t border-ink-100 pt-3">
            <div className="flex items-center justify-between">
              <span className="text-[11px] font-medium text-ink-600">问题清单（{sorted.length}）</span>
              <button className="text-[10px] text-brand-600 hover:text-brand-700"
                onClick={() => setIssuesOpen(true)}>
                查看全部 →
              </button>
            </div>
            {preview.length ? (
              <div className="mt-2 space-y-1.5">
                {preview.map((issue, idx) => {
                  const meta = SEVERITY_META[issue.severity] ?? SEVERITY_META.minor;
                  return (
                    <button key={idx} onClick={() => setIssuesOpen(true)}
                      className="block w-full rounded-lg border border-ink-100 bg-ink-50/40 p-2 text-left hover:border-brand-200">
                      <div className="flex items-start gap-1.5">
                        <Tag t={meta.label} c={meta.color} dot={false} />
                        <span className="min-w-0 flex-1 text-[10px] font-medium leading-4 text-ink-800 line-clamp-2">{issue.title}</span>
                      </div>
                      {issue.detail && <div className="mt-1 text-[9px] leading-4 text-ink-400 line-clamp-2">{issue.detail}</div>}
                    </button>
                  );
                })}
                {sorted.length > preview.length && (
                  <button className="w-full py-1 text-center text-[10px] text-ink-400 hover:text-brand-600"
                    onClick={() => setIssuesOpen(true)}>
                    还有 {sorted.length - preview.length} 项，查看完整清单
                  </button>
                )}
              </div>
            ) : (
              <div className="mt-2 text-[10px] text-ink-400">未发现问题</div>
            )}
          </div>
        </div>
      )}

      <ReviewIssuesModal
        open={issuesOpen}
        requirementId={requirementId}
        title={title}
        score={review?.score ?? 0}
        grade={review?.grade ?? ""}
        verdict={review?.verdict ?? ""}
        reviewedAt={review?.reviewedAt ?? ""}
        stats={stats}
        issues={issues}
        dimensions={dimensions}
        enriching={enriching}
        onClose={() => setIssuesOpen(false)}
        onEnrich={() => void enrich()}
      />
    </Card>
  );
}
