import { useMemo, useState } from "react";
import { requirementsApi } from "@/api";
import type { RequirementReview, ReviewIssue } from "@/api/types";
import type { EnrichAcceptance, EnrichBusinessRule, RequirementEnrichDraft } from "@/api/requirements";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Icon } from "@/components/ui";
import { SEVERITY_META } from "./reviewMeta";
import { ReviewVerdictHeader } from "./ReviewVerdictHeader";
import { ReviewDimensionBars } from "./ReviewDimensionBars";
import { ReviewIssuePreview } from "./ReviewIssuePreview";
import { ReviewIssuesModal } from "./ReviewIssuesModal";
import { RequirementEnrichDraftModal } from "./RequirementEnrichDraftModal";

/** 需求质量评估卡片：容器组件，负责数据加载与评估/补全动作；展示拆为结论区、维度区、问题区三层。 */
export function ReviewCard({ requirementId, title, onEnriched, onReviewed }: {
  requirementId: string;
  title: string;
  onEnriched?: () => void;
  onReviewed?: () => void;
}) {
  const { toast } = useApp();
  const { data: review, reload, loading } = useAsync<RequirementReview | null>(
    () => requirementsApi.reviewDetail(requirementId).catch(() => null),
    [requirementId],
    null,
  );
  const [reviewing, setReviewing] = useState(false);
  const [enriching, setEnriching] = useState(false);
  const [savingEnrich, setSavingEnrich] = useState(false);
  const [enrichDraft, setEnrichDraft] = useState<RequirementEnrichDraft | null>(null);
  const [issuesOpen, setIssuesOpen] = useState(false);
  const [initialSeverity, setInitialSeverity] = useState<string | undefined>(undefined);

  const runReview = async () => {
    setReviewing(true);
    try {
      await requirementsApi.review(requirementId);
      await reload();
      onReviewed?.();
      toast("质量评估已完成");
    } catch (e) {
      toast(e instanceof Error ? e.message : "评估失败");
    } finally {
      setReviewing(false);
    }
  };

  /** 先生成可编辑草稿；只有用户在草稿弹窗点击“确认写入”才会修改需求文档。 */
  const beginEnrich = async () => {
    setEnriching(true);
    try {
      const draft = await requirementsApi.enrichDraft(requirementId);
      setIssuesOpen(false);
      setEnrichDraft(draft);
    } catch (e) {
      toast(e instanceof Error ? e.message : "补全草稿生成失败");
    } finally {
      setEnriching(false);
    }
  };

  const saveEnrich = async (businessRules: EnrichBusinessRule[], acceptance: EnrichAcceptance[]) => {
    setSavingEnrich(true);
    try {
      const applied = await requirementsApi.applyEnrich(requirementId, businessRules, acceptance);
      await reload();
      onEnriched?.();
      setEnrichDraft(null);
      toast(`已写入业务规则 ${applied.businessRules ?? 0} 条、验收标准 ${applied.acceptance ?? 0} 条，建议重新评估`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "补全内容保存失败");
    } finally {
      setSavingEnrich(false);
    }
  };

  const openIssues = (severity?: string) => {
    setInitialSeverity(severity);
    setIssuesOpen(true);
  };
  const closeIssues = () => {
    setIssuesOpen(false);
    setInitialSeverity(undefined);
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
  const aiMissing = dimensions.some((dim) => dim.status === "failed" || dim.status === "partial");

  return (
    <Card className="h-fit" title="质量评估">
      {loading ? (
        <div className="py-6 text-center text-[11px] text-ink-400">加载中…</div>
      ) : !review ? (
        <div className="py-6 text-center">
          <div className="text-[12px] text-ink-500">该需求尚未评估</div>
          <div className="mt-1 text-[11px] text-ink-400">由需求评审 Agent 从完整性、歧义、业务规则、验收标准四个维度打分</div>
          <Btn className="mt-3" loading={reviewing} onClick={() => void runReview()}>
            {!reviewing && <Icon name="activity" size={13} />}
            开始评估
          </Btn>
        </div>
      ) : (
        <div>
          <ReviewVerdictHeader
            score={review.score}
            grade={review.grade}
            verdict={review.verdict}
            reviewedAt={review.reviewedAt}
            counts={counts}
            enriching={enriching}
            aiMissing={dimensions.length > 0 && dimensions.every((dim) => dim.status === "failed" || dim.status === "partial")}
            reviewing={reviewing}
            onEnrich={() => void beginEnrich()}
            onReReview={() => void runReview()}
            onOpenIssues={openIssues}
          />
          {aiMissing && (
            <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[10px] leading-4 text-amber-800">
              AI 语义规则未执行（模型不可用或未配置）。当前维度分只代表引擎规则，不是质量结论；
              完整性、AC、来源与缺口请看下方「完整性评估（确定性）」。
            </div>
          )}
          {dimensions.length > 0 && (
            <div className="mt-3 border-t border-ink-100 pt-3">
              <ReviewDimensionBars dimensions={dimensions} />
            </div>
          )}
          <div className="mt-3 border-t border-ink-100 pt-3">
            <ReviewIssuePreview
              issues={sorted}
              total={stats?.total ?? sorted.length}
              onOpenAll={() => openIssues()}
            />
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
        initialSeverity={initialSeverity}
        onClose={closeIssues}
        onEnrich={() => void beginEnrich()}
      />

      <RequirementEnrichDraftModal
        open={!!enrichDraft}
        draft={enrichDraft}
        saving={savingEnrich}
        onClose={() => setEnrichDraft(null)}
        onSave={(rules, acceptance) => void saveEnrich(rules, acceptance)}
      />
    </Card>
  );
}
