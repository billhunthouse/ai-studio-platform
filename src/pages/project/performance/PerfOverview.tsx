/** 性能测试概览：四项统计 + 最近执行。 */
import { useNavigate } from "react-router-dom";
import { perfApi } from "@/api";
import type { PerfDashboard, PerfExecution } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Card, Stat, Table, Tag } from "@/components/ui";
import { EXEC_TONE, verdictTone } from "./perfMeta";

export function PerfOverview() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const { data, loading } = useAsync<PerfDashboard | null>(
    () => perfApi.dashboard().then((r) => r ?? null).catch(() => null), [projectId], null);

  const recent: PerfExecution[] = data?.recent ?? [];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="压测项目" value={data?.projects ?? 0} />
        <Stat label="压测场景" value={data?.scenarios ?? 0} />
        <Stat label="执行总数" value={data?.executions ?? 0} />
        <Stat label="运行中" value={data?.running ?? 0} />
      </div>

      <Card title="最近执行" extra={<span className="text-[11px] text-ink-400">倒序 · 点击行查看报告</span>}>
        <Table
          cols={["场景", "状态", "样本数", "错误率", "P95", "判定", "开始时间"]}
          loading={loading}
          onRowClick={(i) => navigate(`/project/${projectId}/perf/runs/${recent[i].id}`)}
          rows={recent.map((ex) => [
            <span className="font-medium text-ink-800">{ex.scenarioName || "—"}</span>,
            <Tag t={ex.status} c={EXEC_TONE[ex.status] ?? "gray"} dot={false} />,
            <span className="tabular-nums">{ex.samples}</span>,
            <span className="tabular-nums">{ex.errorRate}%</span>,
            <span className="tabular-nums">{ex.p95}ms</span>,
            ex.sla?.verdict
              ? <Tag t={ex.sla.verdict} c={verdictTone(ex.sla.verdict)} dot={false} />
              : <span className="text-ink-400">—</span>,
            <span className="tabular-nums text-ink-500">{ex.startedAt}</span>,
          ])}
          emptyGuide={{
            title: "还没有压测执行",
            description: "先创建一个压测场景，配置并发与步骤后即可发起压测",
            actionText: "去创建场景",
            onAction: () => navigate(`/project/${projectId}/perf/scenarios`),
          }}
        />
      </Card>
    </div>
  );
}
