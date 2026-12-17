import { useState } from "react";
import type { ReviewDimension } from "@/api/types";
import { Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

/** 维度区：得分 + 语义色进度条，低于 60 分常显"未达标"；维度说明用可点 ? 圆钮行内展开（Icon 无 info 图标的降级方案）。 */
export function ReviewDimensionBars({ dimensions }: { dimensions: ReviewDimension[] }) {
  const [openKey, setOpenKey] = useState<string | null>(null);

  return (
    <div className="space-y-2.5">
      {dimensions.map((dim) => {
        const aiMissing = dim.status === "failed" || dim.status === "partial";
        const failed = !aiMissing && dim.score != null && dim.score < 60;
        const expanded = openKey === dim.key;
        return (
          <div key={dim.key}>
            <div className="mb-1 flex items-center justify-between text-[12px]">
              <span className="flex items-center gap-1 text-ink-600">
                {dim.name}
                {dim.summary && (
                  <button
                    type="button"
                    aria-label={`查看${dim.name}说明`}
                    aria-expanded={expanded}
                    onClick={() => setOpenKey(expanded ? null : dim.key)}
                    className={cx(
                      "grid h-4 w-4 place-items-center rounded-full text-[11px] leading-none transition-colors",
                      expanded ? "bg-brand-500 text-white" : "bg-ink-100 text-ink-400 hover:bg-ink-200 hover:text-ink-600",
                    )}
                  >
                    ?
                  </button>
                )}
              </span>
              <span className="flex items-center gap-1.5">
                {failed && <Tag t="未达标" c="red" dot={false} />}
                {aiMissing && <Tag t="AI 未执行" c="gray" dot={false} />}
                <span className={cx("tabular-nums", dim.score == null ? "text-ink-400" : "text-ink-700")}>
                  {dim.score == null ? "—" : aiMissing ? `引擎 ${dim.score} 分` : `${dim.score} 分`}
                </span>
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
            {expanded && dim.summary && (
              <div className="mt-1 rounded-md bg-ink-50 px-2 py-1.5 text-[11px] leading-5 text-ink-500">{dim.summary}</div>
            )}
          </div>
        );
      })}
    </div>
  );
}
