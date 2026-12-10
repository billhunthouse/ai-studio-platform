import type { ReviewIssue } from "@/api/types";
import { Icon, Tag } from "@/components/ui";
import { SEVERITY_META } from "./reviewMeta";

/** 问题区：按严重度排序的 Top 2 预览 + 唯一的「查看全部」入口，避免多个跳转同一弹窗的重复入口。 */
export function ReviewIssuePreview({ issues, total, onOpenAll }: {
  /** 已按严重度排序的问题列表 */
  issues: ReviewIssue[];
  total: number;
  onOpenAll: () => void;
}) {
  const preview = issues.slice(0, 2);

  return (
    <div>
      <div className="text-[12px] font-medium text-ink-600">问题清单（{total}）</div>
      {preview.length === 0 ? (
        <div className="mt-2 text-[11px] text-ink-400">未发现问题</div>
      ) : (
        <div className="mt-2 space-y-1.5">
          {preview.map((issue, idx) => {
            const meta = SEVERITY_META[issue.severity] ?? SEVERITY_META.minor;
            return (
              <div key={idx} className="rounded-lg border border-ink-100 bg-ink-50/40 p-2">
                <div className="flex items-start gap-1.5">
                  <Tag t={meta.label} c={meta.color} dot={false} />
                  <span className="min-w-0 flex-1 text-[11px] font-medium leading-5 text-ink-800 line-clamp-2">{issue.title}</span>
                </div>
                {issue.detail && (
                  <div className="mt-1 text-[11px] leading-5 text-ink-400 line-clamp-2">{issue.detail}</div>
                )}
              </div>
            );
          })}
          <button
            type="button"
            onClick={onOpenAll}
            className="flex w-full items-center justify-center gap-1 rounded-lg border border-brand-100 bg-brand-50/50 py-1.5 text-[12px] font-medium text-brand-600 transition-colors hover:bg-brand-50 hover:text-brand-700"
          >
            查看全部 {total} 项问题
            <Icon name="arrow-right" size={12} />
          </button>
        </div>
      )}
    </div>
  );
}
