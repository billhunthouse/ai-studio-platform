import { useEffect, useState } from "react";
import { codeviewsApi } from "@/api";
import type { CaseCompare } from "@/api/types";
import { Card, Stat, Table, Tag } from "@/components/ui";

/**
 * 接口用例对照（对照代码分析手册 3.3）：
 * 代码接口 ↔ 平台 API 用例的覆盖、缺口、全是跳过、悬空引用。
 */
export function CaseCompareCard({ repoId }: { repoId: string }) {
  const [data, setData] = useState<CaseCompare | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!repoId) { setData(null); return; }
    codeviewsApi.casesCompare(repoId)
      .then(setData)
      .catch((err) => { setData(null); setError(err instanceof Error ? err.message : "读取失败"); });
  }, [repoId]);

  if (!data) {
    return (
      <Card title="接口用例对照">
        <div className="px-2 py-4 text-xs text-ink-400">{error || "选择仓库后显示代码接口与平台用例的对照"}</div>
      </Card>
    );
  }

  const { stats } = data;
  return (
    <Card
      title={`接口用例对照 · ${data.repoName || "全部接口"}`}
      extra={<span className="text-[10px] text-ink-400">{data.note}</span>}
    >
      <div className="grid grid-cols-4 gap-3">
        <Stat label="代码接口" value={stats.interfaces} />
        <Stat label="有用例" value={stats.withCases} />
        <Stat label="没有用例" value={stats.withoutCases} />
        <Stat label="用例悬空（代码里找不到接口）" value={stats.unmatchedCases} />
      </div>

      {data.withoutCases.length > 0 && (
        <div className="mt-3">
          <div className="mb-1.5 text-xs font-medium">
            没有 API 用例的接口（{stats.withoutCases}{data.withoutCases.length < stats.withoutCases ? `，仅显示前 ${data.withoutCases.length}` : ""}）
          </div>
          <Table
            cols={["接口", "摘要", "入口", ""]}
            rows={data.withoutCases.slice(0, 30).map((i) => [
              `${i.method} ${i.path}`, i.summary, <span key="e" className="font-mono text-[10px]">{i.entryPoint || "—"}</span>,
              <Tag key="t" t="待补用例" c="amber" dot={false} />,
            ])}
          />
        </div>
      )}

      {data.allSkippedInterfaces.length > 0 && (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/40 p-2">
          <div className="mb-1 text-[11px] font-medium text-amber-700">
            有用例但最近执行全是跳过的接口（{stats.allSkipped}）
          </div>
          <div className="flex flex-wrap gap-1.5">
            {data.allSkippedInterfaces.map((i) => (
              <span key={i.apiId} className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-ink-600">
                {i.method} {i.path}
              </span>
            ))}
          </div>
        </div>
      )}

      {data.unmatchedCases.length > 0 && (
        <div className="mt-3">
          <div className="mb-1.5 text-xs font-medium text-rose-600">
            用例请求了、但代码里找不到的接口（{stats.unmatchedCases}）——路径写错或接口已下线
          </div>
          <Table
            cols={["用例", "标题", "relatedApi", "最近结果"]}
            rows={data.unmatchedCases.slice(0, 30).map((c) => [
              c.caseId, c.title,
              <span key="r" className="font-mono text-[10px]">{c.relatedApi}</span>,
              c.lastVerdict || "—",
            ])}
          />
        </div>
      )}

      {stats.interfaces === 0 && (
        <div className="mt-2 text-[11px] text-ink-400">该仓库范围内没有代码接口（需先扫描调用图/登记接口）。</div>
      )}
    </Card>
  );
}