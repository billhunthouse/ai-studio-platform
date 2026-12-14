import type { qualityApi } from "@/api/quality";
import type { QualityCatalog, QualityReview, QualityStatus, QualityWorkspace } from "@/api/types";
import { Tag } from "@/components/ui";

export interface QualityProps {
  pid: string;
  api: ReturnType<typeof qualityApi>;
  workspace: QualityWorkspace;
  catalog: QualityCatalog;
  refresh: () => Promise<void>;
}

export const json = (value: unknown) => JSON.stringify(value, null, 2);
export const date = (value: string) => new Date(value).toLocaleString("zh-CN", { hour12: false });
export const errorText = (error: unknown) => error instanceof Error ? error.message : "操作失败";

export function ResultTag({ status }: { status: QualityStatus }) {
  const meta = { pass: ["通过", "green"], review: ["待检查", "amber"], block: ["阻断", "red"] } as const;
  return <Tag t={meta[status][0]} c={meta[status][1]} />;
}

export function ReviewTag({ status }: { status: QualityReview }) {
  const meta = { pending: ["待审批", "amber"], approved: ["已审批", "green"], rejected: ["已退回", "red"] } as const;
  return <Tag t={meta[status][0]} c={meta[status][1]} />;
}

export function Code({ value }: { value: unknown }) {
  return <pre className="max-h-80 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-ink-50 p-3 text-xs">
    {typeof value === "string" ? value : json(value)}
  </pre>;
}

export const selectClass = "h-9 min-w-0 w-full rounded-lg border border-line bg-white px-3 text-[13px] text-ink-700";
export const errorClass = "text-xs text-rose-700";
