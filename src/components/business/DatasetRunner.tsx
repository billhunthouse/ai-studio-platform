import { useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiResponse } from "@/api/types";
import type { DataSet } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Input, Select, Table, Tag } from "@/components/ui";

/** 把字符串里的 ${字段} 按数据行替换（数据集参数化执行，地基三） */
export function fillRow(text: string, row: Record<string, unknown>): string {
  return text.replace(/\$\{([A-Za-z_][\w]*)\}/g, (m, key: string) => (key in row ? String(row[key]) : m));
}

export interface DatasetRequest {
  method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH";
  url: string;
  body: string;
  auth: "admin" | "customer" | "none";
  headers: Record<string, string>;
  assertions: { type: string; expression: string; expected: string }[];
}

interface Props {
  datasets: DataSet[];
  /** 按数据行构造真实请求（row 已可用于 ${字段} 替换） */
  buildRequest: (row: Record<string, unknown>) => DatasetRequest;
}

/** 测试数据面板：选择数据集 → 全部/指定行 → 逐行执行并汇总结果 */
export function DatasetRunner({ datasets, buildRequest }: Props) {
  const { toast } = useApp();
  const [datasetId, setDatasetId] = useState("");
  const [rowMode, setRowMode] = useState<"all" | "index">("all");
  const [rowIndex, setRowIndex] = useState("1");
  const [running, setRunning] = useState(false);
  const [results, setResults] = useState<{ status: number; ok: boolean }[]>([]);

  const options = datasets.map((d) => `${d.name}（${d.rowCount} 行）`);
  const selected = datasets.find((d) => d.id === datasetId);

  const run = async () => {
    if (!selected) { toast("请先选择数据集"); return; }
    const rows = rowMode === "all" ? selected.rows : [selected.rows[Number(rowIndex) - 1]].filter(Boolean);
    if (rows.length === 0) { toast("指定的数据行不存在"); return; }
    setRunning(true);
    setResults([]);
    const collected: { status: number; ok: boolean }[] = [];
    try {
      for (const row of rows) {
        const request = buildRequest(row);
        const response: ApiResponse = await apiTestApi.send({
          method: request.method,
          url: fillRow(request.url, row),
          body: request.method === "GET" ? "" : fillRow(request.body, row),
          auth: request.auth,
          headers: Object.fromEntries(Object.entries(request.headers).map(([k, v]) => [k, fillRow(v, row)])),
          assertions: request.assertions,
        });
        collected.push({ status: response.status, ok: response.assertionsPassed === response.assertionsTotal });
        setResults([...collected]);
      }
      toast(`已按 ${rows.length} 行数据执行`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "参数化执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="rounded-lg border border-ink-100 bg-ink-50/40 p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="shrink-0 whitespace-nowrap text-[11px] font-medium text-ink-600">测试数据</span>
        <Select
          className="min-w-[180px] flex-1"
          opts={["", ...options]}
          value={selected ? `${selected.name}（${selected.rowCount} 行）` : ""}
          onChange={(e) => {
            const picked = datasets.find((d) => `${d.name}（${d.rowCount} 行）` === e.target.value);
            setDatasetId(picked?.id ?? "");
            setRowIndex("1");
            setResults([]);
          }}
        />
        <Select className="w-32 shrink-0" opts={["全部数据行", "指定数据行"]}
          value={rowMode === "all" ? "全部数据行" : "指定数据行"}
          onChange={(e) => setRowMode(e.target.value === "全部数据行" ? "all" : "index")} />
        {rowMode === "index" && <Input className="w-20" value={rowIndex} onChange={(e) => setRowIndex(e.target.value)} />}
        <Btn v="secondary" size="sm" className="shrink-0" onClick={() => void run()} disabled={running || !datasetId}>{running ? "执行中…" : "按数据执行"}</Btn>
        {datasets.length === 0 && <span className="w-full text-[10px] text-ink-400">暂无数据集，请到「数据工厂 → 造数模板」生成</span>}
      </div>
      <div className="mt-1.5 text-[10px] text-ink-400">
        选中数据集后，URL / 请求体 / Header 中的 <code>{"${字段名}"}</code> 会按行替换后逐行执行。
      </div>
      {results.length > 0 && (
        <div className="mt-2 max-h-40 overflow-auto">
          <Table
            cols={["行", "HTTP", "结果"]}
            rows={results.map((r, i) => [String(i + 1), String(r.status),
              <Tag key="r" t={r.ok ? "通过" : "失败"} c={r.ok ? "green" : "red"} dot={false} />])}
          />
        </div>
      )}
    </div>
  );
}