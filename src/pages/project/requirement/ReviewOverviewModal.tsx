import { useNavigate } from "react-router-dom"
import { requirementsApi } from "@/api"
import type { ReviewOverview } from "@/api/types"
import { useAsync } from "@/hooks/useAsync"
import { useApp } from "@/store/app"
import { Btn, Icon, Modal, Tag } from "@/components/ui"
import { cx } from "@/lib/cx"

const GRADE_ORDER = ["优秀", "良好", "基本合格", "需整改", "严重不合格"]
const GRADE_COLOR: Record<string, "green" | "amber" | "red" | "gray"> = {
  优秀: "green",
  良好: "green",
  基本合格: "amber",
  需整改: "amber",
  严重不合格: "red",
}
const VERDICT_ORDER = ["通过", "有条件通过", "不通过"]
const SEVERITY_META: Record<string, {
  label: string
  color: "red" | "amber" | "blue" | "gray"
}> = {
  blocker: { label: "阻断", color: "red" },
  major: { label: "中危", color: "amber" },
  minor: { label: "低危", color: "blue" },
  suggestion: { label: "建议", color: "gray" },
}

function scoreColor(score: number): string {
  if (score >= 75) return "text-emerald-600"
  if (score >= 60) return "text-amber-600"
  return "text-red-600"
}

/** 项目级质量评估概览弹窗：整体评分 + 分布 + 四维度健康度 + 待整改清单。 */
export function ReviewOverviewModal({
  open,
  onClose,
  onReviewAll,
  reviewing,
}: {
  open: boolean
  onClose: () => void
  onReviewAll: () => void
  reviewing: boolean
}) {
  const { projectId } = useApp()
  const navigate = useNavigate()
  const { data: ov } = useAsync<ReviewOverview | null>(
    () => requirementsApi.reviewOverview().catch(() => null),
    [open],
    null,
  )

  const gradeTotal =
    Object.values(ov?.gradeDistribution ?? {}).reduce((a, b) => a + b, 0) || 1
  const verdictTotal =
    Object.values(ov?.verdictDistribution ?? {}).reduce((a, b) => a + b, 0) || 1
  const issueTotal = Object.values(ov?.issueDistribution ?? {}).reduce(
    (a, b) => a + b,
    0,
  )

  const maxGradeCount = Math.max(
    1,
    ...Object.values(ov?.gradeDistribution ?? {}),
  )

  return (
    <Modal
      open={open}
      title="质量评估概览"
      onClose={onClose}
      width="max-w-2xl"
      footer={
        <>
          <Btn v="ghost" onClick={onClose}>
            关闭
          </Btn>
          <Btn loading={reviewing} onClick={onReviewAll}>
            {!reviewing && <Icon name="activity" size={13} />}
            重新评估全部
          </Btn>
        </>
      }
    >
      {!ov ? (
        <div className="py-8 text-center text-[11px] text-ink-400">加载中…</div>
      ) : ov.evaluatedCount === 0 ? (
        <div className="py-10 text-center">
          <div className="text-[13px] text-ink-600">暂无评估记录</div>
          <div className="mt-1 text-[11px] text-ink-400">
            点击下方「重新评估全部」启动首次批量评估
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {/* 整体评估情况 */}
          <div className="flex items-center gap-5 rounded-xl border border-ink-100 bg-ink-50/50 p-4">
            <div className="flex h-20 w-20 shrink-0 flex-col items-center justify-center rounded-2xl bg-white ring-1 ring-inset ring-ink-100">
              <div
                className={cx(
                  "text-[34px] font-bold leading-none tabular-nums",
                  ov.avgScore == null
                    ? "text-ink-300"
                    : scoreColor(ov.avgScore),
                )}
              >
                {ov.avgScore ?? "—"}
              </div>
              <div className="mt-1 text-[10px] text-ink-400">综合平均分</div>
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2 text-[12px] text-ink-600">
                <span className="font-medium">整体评估情况</span>
                <span className="text-ink-300">·</span>
                <span>
                  已评估{" "}
                  <span className="font-semibold text-ink-800">
                    {ov.evaluatedCount}
                  </span>{" "}
                  条需求
                </span>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {VERDICT_ORDER.map((v) => {
                  const n = ov.verdictDistribution[v] ?? 0
                  if (!n) return null
                  return (
                    <Tag
                      key={v}
                      t={`${v} ${n}`}
                      c={
                        v === "通过"
                          ? "green"
                          : v === "有条件通过"
                            ? "amber"
                            : "red"
                      }
                    />
                  )
                })}
              </div>
              <div className="mt-2 text-[11px] text-ink-400">
                问题 {issueTotal} 项 · 阻断 {ov.issueDistribution.blocker ?? 0}{" "}
                · 中危 {ov.issueDistribution.major ?? 0}
              </div>
            </div>
          </div>

          {/* 等级分布 */}
          <div>
            <div className="mb-2 text-[11px] font-medium text-ink-600">
              等级分布
            </div>
            <div className="space-y-1.5">
              {GRADE_ORDER.map((g) => {
                const n = ov.gradeDistribution[g] ?? 0
                return (
                  <div key={g} className="flex items-center gap-2">
                    <span className="w-16 shrink-0 text-[11px] text-ink-500">
                      {g}
                    </span>
                    <div className="h-2 flex-1 rounded-full bg-ink-100">
                      <div
                        className={cx(
                          "h-2 rounded-full",
                          g === "优秀" || g === "良好"
                            ? "bg-emerald-500"
                            : g === "严重不合格"
                              ? "bg-red-500"
                              : "bg-amber-500",
                        )}
                        style={{ width: `${(n / maxGradeCount) * 100}%` }}
                      />
                    </div>
                    <span className="w-6 shrink-0 text-right text-[11px] tabular-nums text-ink-700">
                      {n}
                    </span>
                  </div>
                )
              })}
            </div>
          </div>

          {/* 四维度健康度 */}
          {ov.dimensionAvg.length > 0 && (
            <div>
              <div className="mb-2 text-[11px] font-medium text-ink-600">
                四维度健康度
              </div>
              <div className="grid grid-cols-2 gap-3">
                {ov.dimensionAvg.map((dim) => (
                  <div
                    key={dim.name}
                    className="rounded-lg border border-ink-100 bg-ink-50/40 p-3"
                  >
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-ink-600">{dim.name}</span>
                      <span
                        className={cx(
                          "tabular-nums font-semibold",
                          dim.avgScore == null
                            ? "text-ink-400"
                            : scoreColor(dim.avgScore),
                        )}
                      >
                        {dim.avgScore == null ? "—" : `${dim.avgScore} 分`}
                      </span>
                    </div>
                    <div className="mt-1.5 h-1.5 rounded-full bg-ink-100">
                      <div
                        className={cx(
                          "h-1.5 rounded-full",
                          dim.avgScore == null
                            ? "bg-ink-200"
                            : dim.avgScore >= 75
                              ? "bg-emerald-500"
                              : dim.avgScore >= 60
                                ? "bg-amber-500"
                                : "bg-red-500",
                        )}
                        style={{
                          width: `${Math.max(0, Math.min(100, dim.avgScore ?? 0))}%`,
                        }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* 问题分布 + 高频问题 */}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <div className="mb-2 text-[11px] font-medium text-ink-600">
                问题严重度分布
              </div>
              <div className="space-y-1.5">
                {Object.entries(SEVERITY_META).map(([sev, meta]) => {
                  const n = ov.issueDistribution[sev] ?? 0
                  return (
                    <div key={sev} className="flex items-center gap-2">
                      <span className="w-12 shrink-0 text-[11px] text-ink-500">
                        {meta.label}
                      </span>
                      <div className="h-2 flex-1 rounded-full bg-ink-100">
                        <div
                          className="h-2 rounded-full bg-current opacity-80"
                          style={{
                            width: `${
                              issueTotal ? (n / issueTotal) * 100 : 0
                            }%`,
                            color:
                              meta.color === "red"
                                ? "#f43f5e"
                                : meta.color === "amber"
                                  ? "#f59e0b"
                                  : meta.color === "blue"
                                    ? "#6366f1"
                                    : "#94a3b8",
                          }}
                        />
                      </div>
                      <span className="w-6 shrink-0 text-right text-[11px] tabular-nums text-ink-700">
                        {n}
                      </span>
                    </div>
                  )
                })}
              </div>
            </div>
            {ov.topIssues.length > 0 && (
              <div>
                <div className="mb-2 text-[11px] font-medium text-ink-600">
                  高频问题
                </div>
                <div className="space-y-1.5">
                  {ov.topIssues.slice(0, 5).map((it) => (
                    <div
                      key={it.title}
                      className="flex items-center gap-2 text-[11px]"
                    >
                      <span className="min-w-0 flex-1 truncate text-ink-600">
                        {it.title}
                      </span>
                      <span className="shrink-0 tabular-nums text-ink-400">
                        ×{it.count}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* 待整改清单 */}
          {ov.needsFix.length > 0 && (
            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="text-[11px] font-medium text-ink-600">
                  待整改需求（&lt;60 分）
                </span>
                <span className="text-[10px] text-ink-400">
                  共 {ov.needsFix.length} 条
                </span>
              </div>
              <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
                {ov.needsFix.map((r) => (
                  <button
                    key={r.requirementId}
                    type="button"
                    onClick={() => {
                      onClose()
                      navigate(
                        `/project/${projectId}/requirements/${r.requirementId}`,
                      )
                    }}
                    className="flex w-full items-center gap-2 rounded-lg border border-ink-100 bg-ink-50/40 px-3 py-2 text-left transition-colors hover:border-brand-200 hover:bg-brand-50/40"
                  >
                    <span
                      className={cx(
                        "w-8 shrink-0 text-center text-[13px] font-bold tabular-nums",
                        scoreColor(r.score),
                      )}
                    >
                      {r.score}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12px] text-ink-700">
                      {r.title}
                    </span>
                    <span className="shrink-0 text-[10px] text-ink-400">
                      {r.verdict}
                    </span>
                    <Icon
                      name="chevron-right"
                      size={12}
                      className="shrink-0 text-ink-300"
                    />
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Modal>
  )
}
