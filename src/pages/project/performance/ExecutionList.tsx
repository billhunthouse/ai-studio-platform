/** 压测执行记录：状态、指标与停止/删除。 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { perfApi } from "@/api";
import type { PerfExecution } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Stat, Table, Tag } from "@/components/ui";
import { EXEC_TONE, verdictTone } from "./perfMeta";

export function ExecutionList() {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const { data, loading, reload } = useAsync(
    () => perfApi.executions().catch(() => [] as PerfExecution[]), [projectId], [] as PerfExecution[]);
  const [tick, setTick] = useState(0);

  const running = data.filter((ex) => ex.status === "运行中" || ex.status === "排队中").length;

  // 有运行中的执行时自动刷新，跑完即停
  useEffect(() => {
    if (running === 0) return;
    const timer = window.setInterval(() => { setTick((t) => t + 1); reload(); }, 2000);
    return () => window.clearInterval(timer);
  }, [running, reload]);

  const stop = async (id: string) => {
    try {
      await perfApi.stop(id);
      toast("已请求停止");
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "停止失败");
    }
  };

  const remove = async (id: string) => {
    if (!window.confirm("删除该执行记录？")) return;
    try {
      await perfApi.removeExecution(id);
      reload();
      toast("已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="执行总数" value={data.length} />
        <Stat label="运行中" value={running} />
        <Stat label="已完成" value={data.filter((ex) => ex.status === "已完成").length} />
        <Stat label="失败 / 停止" value={data.filter((ex) => ex.status === "失败" || ex.status === "已停止").length} />
      </div>

      <Card title="执行记录" extra={<span className="text-[11px] text-ink-400">倒序 · 运行中每 2 秒刷新{tick > 0 ? "" : ""}</span>}>
        <Table
          cols={["场景", "状态", "样本数", "错误率", "P90", "P95", "P99", "TPS", "判定", "开始时间", "操作"]}
          loading={loading}
          onRowClick={(i) => navigate(`/project/${projectId}/perf/runs/${data[i].id}`)}
          rows={data.map((ex) => [
            <span className="font-medium text-ink-800">{ex.scenarioName || "—"}</span>,
            <Tag t={ex.status} c={EXEC_TONE[ex.status] ?? "gray"} dot={false} />,
            <span className="tabular-nums">{ex.samples}</span>,
            <span className="tabular-nums">{ex.errorRate}%</span>,
            <span className="tabular-nums">{ex.p90}</span>,
            <span className="tabular-nums">{ex.p95}</span>,
            <span className="tabular-nums">{ex.p99}</span>,
            <span className="tabular-nums">{ex.tps}</span>,
            ex.sla?.verdict
              ? <Tag t={ex.sla.verdict} c={verdictTone(ex.sla.verdict)} dot={false} />
              : <span className="text-ink-400">—</span>,
            <span className="tabular-nums text-ink-500">{ex.startedAt}</span>,
          ])}
          actions={(i) => (
            <div className="flex items-center gap-1">
              {data[i].status === "运行中" && (
                <Btn v="danger" size="sm" onClick={() => void stop(data[i].id)}>停止</Btn>
              )}
              <Btn v="ghost" size="sm" onClick={() => void remove(data[i].id)}>删除</Btn>
            </div>
          )}
          emptyGuide={{
            title: "还没有压测执行",
            description: "在压测场景页选一个场景点「开始压测」，执行记录会出现在这里",
            actionText: "去压测场景",
            onAction: () => navigate(`/project/${projectId}/perf/scenarios`),
          }}
        />
      </Card>
    </div>
  );
}
