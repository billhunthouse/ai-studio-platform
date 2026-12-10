import { del, downloadPost, get, post, put } from "./http";
import type {
  AiCompileResult, AiDsl, AiExecuteResult, ToolCatalog, ToolRecord, ToolResult, ToolStats,
  VariableFunction, VariableFunctionDef,
} from "./types";

const enc = encodeURIComponent;

export const dataToolsApi = {
  catalog: () => get<ToolCatalog>("/data-tools/catalog"),
  variableCatalog: () => get<VariableFunctionDef[]>("/data-tools/variable-catalog"),

  /** 语法预校验：返回错误信息或 null */
  precheck: (text: string) => post<{ error: string | null }>("/data-tools/precheck", { text }),

  execute: (input: { key: string; params: Record<string, unknown>; save?: boolean; tags?: string[] }) =>
    post<ToolResult>("/data-tools/execute", input),
  batch: (input: { key: string; params: Record<string, unknown>; count: number; save?: boolean; tags?: string[] }) =>
    post<{ values: unknown[]; count: number }>("/data-tools/batch", input),

  records: (filters: { category?: string; tool?: string; tag?: string; q?: string } = {}) => {
    const qs = new URLSearchParams();
    for (const [key, value] of Object.entries(filters)) if (value) qs.set(key, String(value));
    const query = qs.toString();
    return get<ToolRecord[]>(`/data-tools/records${query ? `?${query}` : ""}`);
  },
  record: (id: string) => get<ToolRecord>(`/data-tools/records/${enc(id)}`),
  removeRecord: (id: string) => del<null>(`/data-tools/records/${enc(id)}`),
  stats: () => get<ToolStats>("/data-tools/stats"),

  /* 自定义变量函数 */
  functions: () => get<VariableFunction[]>("/data-tools/functions"),
  createFunction: (input: Partial<VariableFunction>) => post<VariableFunction>("/data-tools/functions", input),
  updateFunction: (id: string, input: Partial<VariableFunction>) =>
    put<VariableFunction>(`/data-tools/functions/${enc(id)}`, input),
  toggleFunction: (id: string, enabled: boolean) =>
    post<VariableFunction>(`/data-tools/functions/${enc(id)}/toggle`, { enabled }),
  removeFunction: (id: string) => del<null>(`/data-tools/functions/${enc(id)}`),
  debugFunction: (id: string, args: Record<string, unknown>) =>
    post<{ ok: boolean; value?: unknown; error?: string; elapsedMs: number }>(
      `/data-tools/functions/${enc(id)}/debug`, { args }),

  /* AI 造数 */
  aiCompile: (input: { sourceType: "text" | "json_example" | "json_schema"; content: string; baseDsl?: AiDsl | null }) =>
    post<AiCompileResult>("/data-tools/ai/compile", input),
  aiExecute: (dsl: AiDsl, count?: number) => post<AiExecuteResult>("/data-tools/ai/execute", { dsl, count }),
  aiSaveAsDataset: (dsl: AiDsl, name: string, count?: number) =>
    post<{ id: string; rowCount: number }>("/data-tools/ai/save-as-dataset", { dsl, name, count }),
  aiSaveAsPerfDataset: (dsl: AiDsl, name: string, count?: number) =>
    post<{ id: string; rowCount: number }>("/data-tools/ai/save-as-perf-dataset", { dsl, name, count }),
  aiExportCsv: (dsl: AiDsl, count?: number) => downloadPost("/data-tools/ai/export-csv", { dsl, count }),
  aiRegisterFunction: (dsl: AiDsl, name: string, description = "") =>
    post<VariableFunction>("/data-tools/ai/register-function", { dsl, name, description }),
};
