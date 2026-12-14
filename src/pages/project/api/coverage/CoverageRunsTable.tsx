import type { CoverageRun } from "@/api/types";
import { Btn, Card, Table, Tag } from "@/components/ui";

const color = (status: string) => /完成/.test(status) ? "green" : /失败|错误|不可用/.test(status) ? "red" : /采集|部分|启动|构建/.test(status) ? "amber" : "gray";

/** 覆盖率运行记录：范围、阶段、环境结果、清理与日志。 */
export function CoverageRunsTable({ runs, onLogs }: { runs: CoverageRun[]; onLogs: (run: CoverageRun) => void }) {
  return (
    <Card title="运行记录" extra={<span className="text-[10px] text-ink-400">每次运行独立构建/启动隔离环境</span>}>
      <Table
        cols={["运行", "范围", "状态", "用例", "采集", "环境", "开始时间", "耗时"]}
        rows={runs.map((run) => [
          <span key="id" className="font-mono text-[11px]">{run.id}</span>,
          <Tag key="scope" t={run.scope === "full" ? "全量" : "部分"} c={run.scope === "full" ? "blue" : "gray"} dot={false} />,
          <Tag key="status" t={run.status} c={color(run.status)} dot={false} />,
          <span key="cases" className="tabular-nums">{run.passed}/{run.caseCount}</span>,
          <span key="cov" className="text-[11px]">
            {run.probe?.error ? "采集失败" : run.overall?.lines?.total
              ? `${Math.round((run.overall.lines.ratio ?? 0) * 1000) / 10}%`
              : run.status}
          </span>,
          <span key="env" className="text-[11px] text-ink-500">
            {run.runtime?.hostPort ? `127.0.0.1:${run.runtime.hostPort}` : run.phase}
            {run.build?.durationMs ? ` · 构建 ${Math.round(run.build.durationMs / 1000)}s` : ""}
          </span>,
          <span key="at" className="text-[11px]">{run.startedAt}</span>,
          <span key="dur" className="text-[11px]">{run.durationMs ? `${Math.round(run.durationMs / 1000)}s` : "—"}</span>,
        ])}
        actions={(index) => (
          <>
            <Btn v="ghost" size="sm" onClick={() => onLogs(runs[index])}>日志</Btn>
            {runs[index].reportId && <span className="text-[10px] text-ink-400">报告 {runs[index].reportId}</span>}
            <Tag t={runs[index].cleanup?.status === "ok" ? "已清理" : "清理异常"} c={runs[index].cleanup?.status === "ok" ? "green" : "red"} dot={false} />
          </>
        )}
      />
    </Card>
  );
}
