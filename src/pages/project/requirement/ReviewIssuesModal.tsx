import { useMemo, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import type { ReviewDimension, ReviewIssue, ReviewStats } from "@/api/types";
import { Btn, Empty, Icon, Modal, Select, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

const SEVERITY_ORDER = ["blocker", "major", "minor", "suggestion"] as const;
const SEVERITY_META: Record<string, { label: string; color: "red" | "amber" | "blue" | "gray"; order: number }> = {
  blocker: { label: "阻断", color: "red", order: 0 },
  major: { label: "中危", color: "amber", order: 1 },
  minor: { label: "低危", color: "blue", order: 2 },
  suggestion: { label: "建议", color: "gray", order: 3 },
};

type Props = {
  open: boolean;
  requirementId: string;
  title: string;
  score: number;
  grade: string;
  verdict: string;
  reviewedAt: string;
  stats?: ReviewStats;
  issues: ReviewIssue[];
  dimensions: ReviewDimension[];
  enriching: boolean;
  onClose: () => void;
  onEnrich: () => void;
};

/** 问题清单全量视图：宽屏双列 + 严重度/维度筛选，解决 300px 侧栏里长文本无法阅读的问题。 */
export function ReviewIssuesModal({
  open,
  requirementId,
  title,
  score,
  grade,
  verdict,
  reviewedAt,
  stats,
  issues,
  dimensions,
  enriching,
  onClose,
  onEnrich,
}: Props) {
  const [severity, setSeverity] = useState("all");
  const [dimension, setDimension] = useState("全部维度");
  const [copied, setCopied] = useState("");
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const navigate = useNavigate();
  const { pid } = useParams<{ pid: string }>();

  /** 同类问题的长原文/建议默认收起，点开才看全文；标题直接跳需求详情。 */
  const compact = (text: string) => text.replace(/\s+/g, " ").trim();
  const goRequirement = () => {
    onClose();
    if (pid && requirementId) navigate(`/project/${pid}/requirements/${requirementId}`);
  };

  const dimensionLabel = (key?: string) => {
    if (!key) return "未分类";
    return dimensions.find((d) => d.key === key || d.name === key)?.name ?? key;
  };

  const dimensionOptions = useMemo(
    () => ["全部维度", ...Array.from(new Set(issues.map((i) => dimensionLabel(i.dimension))))],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [issues, dimensions],
  );

  const counts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const issue of issues) map[issue.severity] = (map[issue.severity] ?? 0) + 1;
    return map;
  }, [issues]);

  const filtered = useMemo(() => {
    const list = issues.filter((i) =>
      (severity === "all" || i.severity === severity) &&
      (dimension === "全部维度" || dimensionLabel(i.dimension) === dimension),
    );
    return [...list].sort((a, b) => (SEVERITY_META[a.severity]?.order ?? 9) - (SEVERITY_META[b.severity]?.order ?? 9));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [issues, severity, dimension, dimensions]);

  const groups = SEVERITY_ORDER
    .map((key) => ({ key, items: filtered.filter((i) => i.severity === key) }))
    .filter((g) => g.items.length > 0);

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      window.setTimeout(() => setCopied(""), 1500);
    } catch {
      setCopied("");
    }
  };

  const chip = (active: boolean) =>
    cx(
      "rounded-md px-2 py-1 text-[11px] transition-colors",
      active ? "bg-brand-500 text-white" : "bg-ink-100 text-ink-600 hover:bg-ink-200",
    );

  return (
    <Modal
      open={open}
      title={`问题清单 · ${title}`}
      width="max-w-3xl"
      onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>关闭</Btn>
        <Btn v="primary" loading={enriching} onClick={onEnrich}>
          <Icon name="sparkles" size={13} />
          按评估建议补全需求
        </Btn>
      </>}
    >
      <div className="space-y-3">
        {/* 摘要条：弹窗内也保留结论，避免滚动后不知道在看谁的问题 */}
        <div className="flex flex-wrap items-center gap-2 rounded-lg bg-ink-50 px-3 py-2">
          <span className={cx("text-[20px] font-bold leading-none tabular-nums", score >= 75 ? "text-emerald-600" : score >= 60 ? "text-amber-600" : "text-red-600")}>
            {score}
          </span>
          <Tag t={grade} c={score >= 75 ? "green" : score >= 60 ? "amber" : "red"} dot={false} />
          <span className="text-[11px] text-ink-600">结论：{verdict}</span>
          <span className="ml-auto text-[10px] text-ink-400">
            {stats ? `共 ${stats.total} 项 · 阻断 ${stats.blocker} · 中危 ${stats.major}` : `共 ${issues.length} 项`} · {reviewedAt}
          </span>
          {requirementId && (
            <button onClick={goRequirement} title="跳转到需求详情"
              className="inline-flex items-center gap-0.5 text-[11px] font-medium text-brand-600 hover:text-brand-700">
              查看需求 <Icon name="arrow-right" size={12} />
            </button>
          )}
        </div>

        {/* 筛选：严重度快捷切换 + 维度下拉 */}
        <div className="flex flex-wrap items-center gap-1.5">
          <button className={chip(severity === "all")} onClick={() => setSeverity("all")}>全部 {issues.length}</button>
          {SEVERITY_ORDER.filter((key) => counts[key] > 0).map((key) => (
            <button key={key} className={chip(severity === key)} onClick={() => setSeverity(key)}>
              {SEVERITY_META[key].label} {counts[key]}
            </button>
          ))}
          <Select className="ml-auto w-36" opts={dimensionOptions} value={dimension}
            onChange={(e) => setDimension(e.target.value)} aria-label="按维度筛选" />
        </div>

        {groups.length === 0 ? (
          <Empty text="当前筛选条件下没有问题" />
        ) : (
          groups.map((group) => (
            <div key={group.key}>
              <div className="mb-1.5 flex items-center gap-2">
                <Tag t={SEVERITY_META[group.key].label} c={SEVERITY_META[group.key].color} dot={false} />
                <span className="text-[10px] text-ink-400">{group.items.length} 项</span>
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {group.items.map((issue, idx) => {
                  const key = `${group.key}-${idx}`;
                  const open = expanded[key] ?? false;
                  const detail = compact(issue.detail ?? "");
                  const suggestion = compact(issue.suggestion ?? "");
                  const long = detail.length > 90 || suggestion.length > 70;
                  return (
                    <article key={key} className="rounded-lg border border-line p-3 transition-colors hover:border-brand-200">
                      <div className="flex items-start justify-between gap-2">
                        <button onClick={goRequirement} title="跳转到需求详情"
                          className="min-w-0 flex-1 text-left text-[12px] font-semibold leading-5 text-ink-900 hover:text-brand-700">
                          {issue.title}
                        </button>
                        <div className="flex shrink-0 items-center gap-0.5">
                          <button onClick={goRequirement} title="跳转到需求详情" aria-label="跳转到需求详情"
                            className="rounded p-1 text-ink-400 hover:bg-ink-100 hover:text-brand-600">
                            <Icon name="arrow-right" size={13} />
                          </button>
                          {issue.suggestion && (
                            <button
                              className="rounded p-1 text-ink-400 hover:bg-ink-100 hover:text-brand-600"
                              title="复制整改建议"
                              aria-label="复制整改建议"
                              onClick={() => void copy(issue.suggestion)}
                            >
                              <Icon name={copied === issue.suggestion ? "check" : "clipboard"} size={13} />
                            </button>
                          )}
                        </div>
                      </div>
                      <div className="mt-1">
                        <Tag t={dimensionLabel(issue.dimension)} c="gray" dot={false} />
                      </div>
                      {detail && (
                        <p className={cx("mt-1.5 text-[11px] leading-5 text-ink-600", !open && long && "line-clamp-2")}>
                          {detail}
                        </p>
                      )}
                      {suggestion && (
                        <div className={cx("mt-2 rounded-md bg-brand-50/70 px-2 py-1.5 text-[11px] leading-5 text-brand-800", !open && long && "line-clamp-2")}>
                          <span className="font-medium">建议：</span>{suggestion}
                        </div>
                      )}
                      {long && (
                        <button onClick={() => setExpanded((s) => ({ ...s, [key]: !open }))}
                          className="mt-1 text-[10px] text-brand-600 hover:text-brand-700">
                          {open ? "收起" : "展开全文"}
                        </button>
                      )}
                    </article>
                  );
                })}
              </div>
            </div>
          ))
        )}
      </div>
    </Modal>
  );
}
