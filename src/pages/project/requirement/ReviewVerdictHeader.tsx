import { Btn, Icon, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDateTime } from "@/lib/time";
import { SEVERITY_CHIP, SEVERITY_META, SEVERITY_ORDER, gradeColor, gradeTextClass, isPassVerdict } from "./reviewMeta";

/** 结论区：一眼看到"多少分、过没过、下一步点哪里"。主动作唯一，重新评估降级为幽灵按钮。 */
export function ReviewVerdictHeader({
  score,
  grade,
  verdict,
  reviewedAt,
  counts,
  enriching,
  aiMissing = false,
  reviewing,
  onEnrich,
  onReReview,
  onOpenIssues,
}: {
  score: number;
  grade: string;
  verdict: string;
  reviewedAt: string;
  counts: Record<string, number>;
  enriching: boolean;
  aiMissing?: boolean;
  reviewing: boolean;
  onEnrich: () => void;
  onReReview: () => void;
  onOpenIssues: (severity: string) => void;
}) {
  const pass = isPassVerdict(verdict);
  const chips = SEVERITY_ORDER.filter((key) => (counts[key] ?? 0) > 0);

  return (
    <div>
      <div className="flex items-center gap-3">
        <div className="flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-2xl bg-ink-50 ring-1 ring-inset ring-ink-100">
          <div className={cx("text-[26px] font-bold leading-none tabular-nums", aiMissing ? "text-ink-400" : gradeTextClass(score))}>{aiMissing ? "—" : score}</div>
          <div className="mt-0.5 text-[11px] text-ink-400">{aiMissing ? "待 AI" : "综合分"}</div>
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5">
            <Tag t={aiMissing ? "待评估" : grade} c={aiMissing ? "gray" : gradeColor(score)} />
            <span className={cx("text-[12px] font-medium", aiMissing ? "text-amber-700" : gradeTextClass(score))}>
              结论：{aiMissing ? "AI 规则未执行，需重新评估" : verdict}
            </span>
          </div>
          {chips.length > 0 && (
            <div className="mt-1.5 flex flex-wrap gap-1">
              {chips.map((key) => (
                <button
                  key={key}
                  className={cx("rounded px-1.5 py-0.5 text-[11px] transition-opacity hover:opacity-75", SEVERITY_CHIP[key])}
                  onClick={() => onOpenIssues(key)}
                  title={`查看全部${SEVERITY_META[key].label}问题`}
                >
                  {SEVERITY_META[key].label} {counts[key]}
                </button>
              ))}
            </div>
          )}
          <div className="mt-1 text-[11px] text-ink-400">评估于 {formatDateTime(reviewedAt)}</div>
        </div>
      </div>

      {/* 主行动线：不通过/需整改时给出唯一主按钮；通过时只保留次要的重新评估 */}
      <div className="mt-3 flex items-center gap-2">
        {pass ? (
          <div className="flex-1 text-[11px] text-ink-400">需求质量已达标，可进入用例设计</div>
        ) : (
          <Btn className="flex-1" loading={enriching} onClick={onEnrich}>
            {!enriching && <Icon name="sparkles" size={13} />}
            一键补全需求
          </Btn>
        )}
        <Btn v="ghost" loading={reviewing} onClick={onReReview}>
          {!reviewing && <Icon name="activity" size={13} />}
          重新评估
        </Btn>
      </div>
    </div>
  );
}
