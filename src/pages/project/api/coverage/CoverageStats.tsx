import type { CoverageBaseline, CoverageDockerStatus, CoverageRun } from "@/api/types";
import { Card, Stat, Tag } from "@/components/ui";

const pct = (v?: number) => (v == null ? "—" : `${Math.round(v * 1000) / 10}%`);

/** 工程基线 + 最近运行 + Docker 状态；没有有效基线时明确显示“未采集”。 */
export function CoverageStats({ baseline, latestRun, docker }: {
  baseline: CoverageBaseline | null;
  latestRun: CoverageRun | null;
  docker: CoverageDockerStatus;
}) {
  const lines = baseline?.overall.lines;
  const methods = baseline?.overall.methods;
  const endpoints = latestRun?.endpoints ?? [];
  const covered = endpoints.filter((item) => (item.chainCovered || 0) + (item.chainPartial || 0) > 0).length;
  const total = endpoints.filter((item) => !["未绑定实现入口", "尚未生成调用图", "未采集"].includes(item.status)).length;
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="工程行覆盖率" value={baseline ? pct(lines?.ratio) : "未采集"}
          hint={baseline ? `全量基线 · ${baseline.capturedAt}` : "尚无成功的全量覆盖率运行"}
          tip="口径：最近一次全量覆盖率运行，且至少一个探针报告成功；部分运行不更新基线。" />
        <Stat label="工程方法覆盖率" value={baseline ? pct(methods?.ratio) : "未采集"}
          hint={baseline ? `${methods?.covered ?? 0}/${methods?.total ?? 0} 个方法` : "配置隔离服务并完成全量运行"} />
        <Stat label="接口链路覆盖" value={total > 0 ? `${covered}/${total}` : "未采集"}
          hint="有真实报告且命中入口/链路中的接口" tip="链路拓扑来自静态调用图，命中来自本次隔离运行报告。" />
        <Stat label="Docker 隔离运行时" value={docker.available ? "可用" : "不可用"}
          hint={docker.available ? `Docker ${docker.version}` : docker.error} />
      </div>
      {!baseline && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[11px] text-amber-700">
          暂无全量覆盖率基线：部分运行、环境启动失败、探针缺失或未采集都不会写入基线。
        </div>
      )}
      {latestRun && latestRun.status !== "已完成" && (
        <div className="rounded-lg border border-line bg-ink-50 px-3 py-2 text-[11px] text-ink-600">
          最近一次运行：<Tag t={latestRun.status} c={latestRun.status === "已完成" ? "green" : "amber"} dot={false} />
          <span className="ml-2">{latestRun.phase || latestRun.error || "详见运行记录与日志"}</span>
          {baseline && <span className="ml-2">当前基线仍为 {baseline.capturedAt} 的有效全量运行。</span>}
        </div>
      )}
      {!docker.available && (
        <Card title="Docker 不可用" bodyClassName="p-3">
          <div className="text-[11px] text-rose-600">{docker.error || "请先启动 Docker 并允许创建容器/网络。"}</div>
        </Card>
      )}
    </div>
  );
}
