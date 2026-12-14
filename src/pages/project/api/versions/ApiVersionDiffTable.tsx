import type { ApiVersionDiffItem } from "@/api/types";
import { Table, Tag } from "@/components/ui";

const BREAKING_LABEL: Record<string, string> = {
  breaking: "破坏性", review: "需确认", compatible: "兼容",
};
const BREAKING_TONE: Record<string, "red" | "amber" | "green"> = {
  breaking: "red", review: "amber", compatible: "green",
};
const CHANGE_LABEL: Record<string, string> = { added: "新增", removed: "删除", modified: "修改" };

function showValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value || "（空）";
  if (typeof value === "boolean") return value ? "true" : "false";
  try { return JSON.stringify(value); } catch { return String(value); }
}

/** 接口版本字段级差异表。 */
export function ApiVersionDiffTable({ items }: { items: ApiVersionDiffItem[] }) {
  if (items.length === 0) {
    return <div className="rounded-lg border border-dashed border-ink-300 p-4 text-center text-[11px] text-ink-400">两个版本之间没有契约差异</div>;
  }
  return (
    <Table
      cols={["字段", "变更", "旧值", "新值", "等级", "说明"]}
      rows={items.map((item) => [
        <span key="f" className="font-mono text-[10px] text-ink-700">{item.field}</span>,
        <Tag key="c" t={CHANGE_LABEL[item.change] ?? item.change} c="gray" dot={false} />,
        <span key="b" className="block max-w-44 truncate font-mono text-[10px] text-ink-500" title={showValue(item.before)}>{showValue(item.before)}</span>,
        <span key="a" className="block max-w-44 truncate font-mono text-[10px] text-ink-700" title={showValue(item.after)}>{showValue(item.after)}</span>,
        <Tag key="l" t={BREAKING_LABEL[item.breaking] ?? item.breaking} c={BREAKING_TONE[item.breaking] ?? "gray"} dot={false} />,
        <span key="r" className="text-[11px] text-ink-600">{item.reason}</span>,
      ])}
    />
  );
}
