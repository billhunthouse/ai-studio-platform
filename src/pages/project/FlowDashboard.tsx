import { flowApi } from "@/api";
import type { FlowDashboard } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { Bars, Card, Empty, Stat, Tag } from "@/components/ui";

export function FlowDashboard() {
  const { data: d } = useAsync(() => flowApi.dashboard(), [], null as FlowDashboard | null);

  if (!d) return null;
  const levels = ["L1", "L2", "L3"];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="流程运行总数" value={d.totalRuns} hint={`${d.templateCount} 个流程模板`} />
        <Stat label="L3 自动通过率" value={`${(d.autoPassRate * 100).toFixed(0)}%`} hint="无人工介入即通过的 L3 运行占比" />
        <Stat label="人工介入率" value={`${(d.interventionRate * 100).toFixed(0)}%`} up={d.interventionRate < 0.3} hint="含至少一次人工干预的运行占比" />
        <Stat label="规范命中违规" value={d.topViolations.reduce((s, v) => s + v.count, 0)} up={false} hint="全部运行累计命中次数" />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card title="L 级别使用占比">
          <Bars data={levels.map((l) => d.levelDist[l] ?? 0)} labels={levels} />
          <div className="flex gap-4 mt-2 text-xs text-ink-500">
            {levels.map((l) => (
              <span key={l}><Tag t={l} c={l === "L3" ? "green" : l === "L2" ? "amber" : "gray"} /> {d.levelDist[l] ?? 0} 次（{((d.levelRatio[l] ?? 0) * 100).toFixed(0)}%）</span>
            ))}
          </div>
        </Card>
        <Card title="人工干预原因分布">
          {d.interventionReasons.length === 0 ? <Empty text="暂无人工干预记录" /> : (
            <table className="w-full text-xs">
              <thead><tr className="bg-ink-50 text-ink-500 text-left"><th className="px-3 py-2">干预原因</th><th className="px-3 py-2">次数</th></tr></thead>
              <tbody>
                {d.interventionReasons.map((r) => (
                  <tr key={r.reason} className="border-t border-ink-100"><td className="px-3 py-2">{r.reason}</td><td className="px-3 py-2 tabular-nums">{r.count}</td></tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>

      <Card title="规范命中违规 TOP（反哺规则库迭代）">
        {d.topViolations.length === 0 ? <Empty text="暂无违规命中" /> : (
          <table className="w-full text-xs">
            <thead><tr className="bg-ink-50 text-ink-500 text-left">
              <th className="px-3 py-2">规则</th><th className="px-3 py-2">命中次数</th>
              <th className="px-3 py-2">阻断</th><th className="px-3 py-2">中危</th><th className="px-3 py-2">低危</th>
              <th className="px-3 py-2">迭代建议</th>
            </tr></thead>
            <tbody>
              {d.topViolations.map((v) => (
                <tr key={v.rule} className="border-t border-ink-100">
                  <td className="px-3 py-2">{v.rule}</td>
                  <td className="px-3 py-2 tabular-nums">{v.count}</td>
                  <td className="px-3 py-2"><Tag t={String(v.blocker)} c={v.blocker ? "red" : "gray"} dot={false} /></td>
                  <td className="px-3 py-2"><Tag t={String(v.major)} c={v.major ? "amber" : "gray"} dot={false} /></td>
                  <td className="px-3 py-2"><Tag t={String(v.minor)} c="gray" dot={false} /></td>
                  <td className="px-3 py-2 text-ink-500">
                    {v.blocker === 0 && v.count >= 3 ? "高频低危，考虑降级为提示" : v.blocker > 0 ? "阻断有效，保留" : "持续观察"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}
