import { useEffect, useState } from "react";
import { apiTestApi } from "@/api";
import type { ApiExecution } from "@/api/types";
import { useApp } from "@/store/app";
import { Tag } from "@/components/ui";

const TONE: Record<string, "green" | "red" | "amber" | "gray" | "blue"> = {
  通过: "green", 失败: "red", 错误: "red", 已停止: "gray", 执行中: "blue", 待执行: "amber",
};

/** 实体相关的最近执行记录；点击一条打开完整报告。 */
export function ExecutionHistory({ caseId, scenarioId, suiteId, refreshKey = "", limit = 6, title = "最近执行记录", onSelect }: {
  caseId?: string;
  scenarioId?: string;
  suiteId?: string;
  refreshKey?: string;
  limit?: number;
  title?: string;
  onSelect: (report: ApiExecution) => void;
}) {
  const { toast } = useApp();
  const [reports, setReports] = useState<ApiExecution[]>([]);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!caseId && !scenarioId && !suiteId) {
      setReports([]);
      return;
    }
    let alive = true;
    setLoading(true);
    apiTestApi.reports({ caseId, scenarioId, suiteId })
      .then((items) => {
        if (!alive) return;
        const sorted = [...items].sort((a, b) =>
          String(b.startedAt ?? b.createdAt ?? "").localeCompare(String(a.startedAt ?? a.createdAt ?? "")));
        setReports(sorted);
      })
      .catch(() => { if (alive) setReports([]); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [caseId, scenarioId, suiteId, refreshKey]);

  const select = async (report: ApiExecution) => {
    try {
      const full = await apiTestApi.report(report.id);
      onSelect({ ...report, ...full, trigger: report.trigger });
    } catch (err) {
      toast(err instanceof Error ? err.message : "执行详情加载失败");
    }
  };

  if (!caseId && !scenarioId && !suiteId) return null;

  return (
    <div>
      <div className="mb-1 flex items-center gap-1.5">
        <span className="text-[11px] font-medium text-ink-700">{title}</span>
        <span className="text-[10px] text-ink-400">点击可查看完整报告</span>
      </div>
      <div className="max-h-44 space-y-1 overflow-auto">
        {loading && <div className="py-2 text-[10px] text-ink-400">加载中…</div>}
        {!loading && reports.length === 0 && <div className="py-2 text-[10px] text-ink-400">暂无执行记录</div>}
        {reports.slice(0, limit).map((report) => (
          <button key={report.id} type="button" onClick={() => void select(report)}
            className="flex w-full items-center gap-2 rounded-lg border border-line bg-white px-2.5 py-1.5 text-left hover:bg-ink-50">
            <Tag t={report.status ?? report.result} c={TONE[report.status ?? ""] ?? "gray"} dot={false} />
            <span className="text-[10px] text-ink-500">{report.executionType ?? "套件"}</span>
            <span className="min-w-0 flex-1 truncate text-[10px] text-ink-400">
              {report.startedAt ?? report.createdAt ?? report.time}
            </span>
            <span className="text-[10px] tabular-nums text-ink-600">{report.passed}/{report.total}</span>
            <span className="text-[10px] text-ink-400">{report.duration}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
