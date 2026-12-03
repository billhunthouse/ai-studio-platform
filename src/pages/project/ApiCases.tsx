import { useState } from "react";
import { apiTestApi, testcasesApi } from "@/api";
import type { ApiEndpoint, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Input, Stat } from "@/components/ui";
import { ApiCaseGroups } from "./testcase/ApiCaseGroups";

/** API 测试 → 接口用例：自动生成的 API 自动化用例，按接口维度聚合（P0–P2 分布） */
export function ApiCases() {
  const { toast } = useApp();
  const [query, setQuery] = useState("");
  const [generatingAll, setGeneratingAll] = useState(false);
  const { data: cases, reload: reloadCases } = useAsync(
    () => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: apiDefs } = useAsync(
    () => apiTestApi.definitions().catch(() => []), [], [] as ApiEndpoint[]);

  const apiCases = cases.filter((c) => (c.caseType ?? (c.relatedApi ? "api" : "functional")) === "api");
  const withCases = new Set(apiCases.map((c) => (c.relatedApi || "").trim())).size;
  const covered = apiCases.filter((c) => c.lastRun?.verdict === "通过").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="接口用例" value={apiCases.length} />
        <Stat label="覆盖接口" value={`${withCases}/${apiDefs.length}`} />
        <Stat label="自检通过" value={covered} />
        <Stat label="P0 用例" value={apiCases.filter((c) => c.priority === "P0").length} />
      </div>

      <Card title="接口用例（按接口聚合）"
        extra={<div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">点行展开用例明细 · 行内可补齐某接口的用例</span>
          <Input className="h-7 w-48 text-[11px]" placeholder="搜索接口/用例" value={query}
            onChange={(e) => setQuery(e.target.value)} />
          <Btn v="secondary" size="sm" loading={generatingAll}
            title="为所有无用例的接口按契约生成（幂等，已存在的跳过）"
            onClick={async () => {
              setGeneratingAll(true);
              let total = 0;
              try {
                const used = new Set(apiCases.map((c) => (c.relatedApi || "").trim()));
                for (const d of apiDefs) {
                  const key = `${d.method} ${d.path}`;
                  if (used.has(key)) continue;
                  const r = await apiTestApi.generateCases({ method: d.method, path: d.path, run: true });
                  total += r.created;
                }
                reloadCases();
                toast(total > 0 ? `已补齐 ${total} 条接口用例` : "所有接口均已有用例");
              } catch (e) {
                toast(e instanceof Error ? e.message : "批量生成失败");
              } finally {
                setGeneratingAll(false);
              }
            }}>
            为未覆盖接口补齐
          </Btn>
        </div>}>
        <ApiCaseGroups cases={cases} apiDefs={apiDefs} query={query} onReload={reloadCases} />
      </Card>
    </div>
  );
}
