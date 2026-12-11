import type { ApiSourceRef, ApiSourceType } from "@/api/types";
import { Tag } from "@/components/ui";

const LABELS: Record<ApiSourceType, string> = {
  SPEC: "规范", CODE_SCAN: "代码扫描", DOC_PARSE: "需求", HUMAN: "手工", AI_INFER: "AI", OTEL_RUNTIME: "运行时",
};
const TONES: Record<ApiSourceType, "blue" | "green" | "amber" | "gray"> = {
  SPEC: "blue", CODE_SCAN: "green", DOC_PARSE: "amber", HUMAN: "gray", AI_INFER: "blue", OTEL_RUNTIME: "gray",
};

/** 接口来源证据徽标：一条接口可同时来自规范、扫描、需求与人工。传 onOpen 后可点击查看详情。 */
export function SourceBadges({ sources, stale, onOpen }: {
  sources?: ApiSourceRef[];
  stale?: boolean;
  onOpen?: () => void;
}) {
  const unique = Array.from(new Map((sources ?? []).map((ref) => [ref.type, ref])).values());
  const badges = (
    <span className="flex flex-wrap items-center gap-1">
      {unique.length === 0 && <span className="text-[10px] text-ink-300">—</span>}
      {unique.slice(0, 3).map((ref) => (
        <Tag key={ref.type} t={LABELS[ref.type] ?? ref.type} c={TONES[ref.type] ?? "gray"} dot={false} />
      ))}
      {unique.length > 3 && <span className="text-[10px] text-ink-400">+{unique.length - 3}</span>}
      {stale && <Tag t="可能已删除" c="amber" dot={false} />}
    </span>
  );
  if (!onOpen) return badges;
  return (
    <button type="button" onClick={onOpen} title="查看来源详情"
      className="rounded-md text-left transition-colors hover:bg-brand-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-300">
      {badges}
    </button>
  );
}
