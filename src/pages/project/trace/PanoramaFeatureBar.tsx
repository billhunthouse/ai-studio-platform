import type { PanoramaFeature } from "@/api/trace";
import { Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

/** 功能点/业务规则 chip 条（来自 PRD）：点击功能点高亮并滚动到其关联接口节点 */
export function PanoramaFeatureBar({
  features,
  businessRules,
  active,
  onPick,
}: {
  features: PanoramaFeature[];
  businessRules: Array<{ text: string; evidence: string }>;
  active: string;
  onPick: (feature: PanoramaFeature | null) => void;
}) {
  if (features.length === 0 && businessRules.length === 0) return null;
  return (
    <div className="rounded-card border border-line bg-white px-4 py-3">
      {features.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-[11px] font-medium text-ink-500">功能点</span>
          {features.map((f) => (
            <button
              key={f.id || f.name}
              onClick={() => onPick(active === (f.id || f.name) ? null : f)}
              title={f.matchedApiIds.length ? `关联接口 ${f.matchedApiIds.length} 个` : "未关联到已登记接口"}
              className={cx(
                "inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] ring-1 ring-inset transition-colors",
                active === (f.id || f.name)
                  ? "bg-brand-500 text-white ring-brand-500"
                  : f.matchedApiIds.length
                    ? "bg-white text-ink-700 ring-ink-200 hover:bg-brand-50"
                    : "bg-ink-50 text-ink-400 ring-ink-200",
              )}
            >
              <span className="font-mono text-[10px] opacity-70">{f.id}</span>
              {f.name}
            </button>
          ))}
        </div>
      )}
      {businessRules.length > 0 && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 border-t border-ink-100 pt-2">
          <span className="mr-1 text-[11px] font-medium text-ink-500">业务规则</span>
          {businessRules.slice(0, 6).map((r, i) => (
            <span key={i} className="inline-flex items-center gap-1 text-[11px] text-ink-600">
              <Tag t={`R${i + 1}`} c="amber" dot={false} />
              <span className="max-w-72 truncate" title={r.text}>{r.text}</span>
            </span>
          ))}
          {businessRules.length > 6 && (
            <span className="text-[10px] text-ink-400">… 共 {businessRules.length} 条</span>
          )}
        </div>
      )}
    </div>
  );
}
