import type { ToolCall } from "@/api/types";
import { cx } from "@/lib/cx";

/**
 * 任务阶段进度条（批次 3）：按工具调用记录推导当前阶段。
 * 推导不出（普通问答）时返回 null 不展示——不虚构进度。
 */

/** 工具名 → 阶段类别 */
const TOOL_STAGE: { match: RegExp; stage: string }[] = [
  { match: /search|list_|get_|query_|recall/i, stage: "找依据" },
  { match: /orchestrate|plan|design/i, stage: "设计" },
  { match: /create_|generate|import/i, stage: "生成" },
  { match: /transition|finish|review/i, stage: "入库/流转" },
];

/** 从工具调用推导阶段序列与当前位置 */
export function deriveStages(toolCalls?: ToolCall[], hasConfirm?: boolean): { stages: string[]; current: number } | null {
  if (!toolCalls?.length) return null;
  const seen: string[] = [];
  for (const t of toolCalls) {
    if (t.name === "knowledge.search") continue; // 默认检索不计入阶段
    const rule = TOOL_STAGE.find((r) => r.match.test(t.name));
    if (rule && !seen.includes(rule.stage)) seen.push(rule.stage);
  }
  if (!seen.length) return null;
  const stages = hasConfirm ? [...seen, "【确认】"] : seen;
  return { stages, current: seen.length - 1 };
}

export function StageProgress({ stages, current }: { stages: string[]; current: number }) {
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1 border-t border-line/70 pt-2 text-[10px]">
      <span className="text-ink-400">流程：</span>
      {stages.map((s, i) => {
        const isGate = s.includes("【确认】");
        const state = i < current ? "done" : i === current ? "current" : "todo";
        return (
          <span key={`${s}-${i}`} className="flex items-center gap-1">
            {i > 0 && <span className="text-ink-300">→</span>}
            <span className={cx(
              "rounded-full px-2 py-0.5",
              state === "done" && "bg-emerald-50 text-emerald-600",
              state === "current" && (isGate ? "bg-brand-100 font-semibold text-brand-700" : "bg-brand-50 font-medium text-brand-600"),
              state === "todo" && "bg-ink-50 text-ink-400",
            )}>
              {state === "done" ? "✓ " : ""}{isGate && state === "current" ? "等待确认 · " : ""}{s.replace("【", "").replace("】", "")}
            </span>
          </span>
        );
      })}
    </div>
  );
}
