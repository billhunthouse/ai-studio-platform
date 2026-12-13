import type { Requirement } from "@/api/types";
import type { MatrixRow, TraceRelation } from "@/api/trace";

export const TRACE_TABS = [
  { key: "overview", label: "总览" }, { key: "chain", label: "关联链路" },
  { key: "pending", label: "关系复核" }, { key: "matrix", label: "追踪矩阵" },
  { key: "semantics", label: "关系说明" },
] as const;
export type TraceTab = typeof TRACE_TABS[number]["key"];
export const TRACE_TYPES: Record<string, string> = {
  requirement: "需求", page: "功能页面", api: "接口", code_artifact: "实现代码", table: "数据表",
};

export function traceTab(value: string | null): TraceTab {
  return TRACE_TABS.find(tab => tab.key === value)?.key ?? "overview";
}

export function filterTraceRequirements(items: Requirement[], rows: MatrixRow[], params: URLSearchParams) {
  const matrix = new Map(rows.map(row => [row.id, row]));
  const query = (params.get("q") ?? "").trim().toLowerCase();
  return items.filter(item => {
    if (query && !`${item.id} ${item.title}`.toLowerCase().includes(query)) return false;
    if (params.get("scope") === "main" && item.parentId) return false;
    if (params.get("scope") === "sub" && !item.parentId) return false;
    for (const key of ["status", "priority", "owner"] as const) {
      if (params.get(key) && params.get(key) !== item[key]) return false;
    }
    const row = matrix.get(item.id), coverage = params.get("coverage");
    if (coverage && !row) return false;
    if (coverage === "missing" && row!.missing.length === 0) return false;
    if (coverage === "unlinked" && row!.missing.length !== 4) return false;
    if (coverage === "complete" && row!.missing.length !== 0) return false;
    return true;
  });
}

export function existingRequirementLink(relations: TraceRelation[], requirementId: string, type: string, id: string) {
  const relationType = type === "page" ? "SPLITS_INTO" : type === "api" ? "TRIGGERS" : null;
  return relations.find(relation => relation.src.type === "requirement" && relation.src.id === requirementId
    && relation.dst.type === type && relation.dst.id === id && relation.relType === relationType);
}

export function traceReturnPath(pid: string, state: unknown) {
  const fallback = `/project/${encodeURIComponent(pid)}/trace`;
  const value = state && typeof state === "object" ? (state as { traceReturnTo?: unknown }).traceReturnTo : null;
  if (typeof value !== "string" || !value.startsWith("/") || value.startsWith("//") || /[\\\u0000-\u001f]/.test(value)) return fallback;
  try {
    const url = new URL(value, "http://trace.local");
    const allowed = url.pathname === fallback || url.pathname === `${fallback}/panorama`;
    return url.origin === "http://trace.local" && allowed ? url.pathname + url.search : fallback;
  } catch { return fallback; }
}
