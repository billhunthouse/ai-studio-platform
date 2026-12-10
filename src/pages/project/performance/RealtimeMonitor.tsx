/** 实时趋势图：纯 SVG 折线，无第三方图表库。 */
import { Card, Empty, Select } from "@/components/ui";
import type { PerfMetricPoint } from "@/api/types";

function Sparkline({ values, color, unit }: { values: number[]; color: string; unit: string }) {
  const width = 320;
  const height = 64;
  if (values.length === 0) return <div className="h-16 rounded bg-ink-50" />;
  const max = Math.max(...values, 1);
  const step = values.length > 1 ? width / (values.length - 1) : width;
  const points = values.map((v, i) => `${(i * step).toFixed(1)},${(height - (v / max) * (height - 6) - 3).toFixed(1)}`).join(" ");
  const last = values[values.length - 1];
  return (
    <div>
      <svg viewBox={`0 0 ${width} ${height}`} className="h-16 w-full" preserveAspectRatio="none">
        <polyline points={points} fill="none" stroke={color} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
      </svg>
      <div className="mt-1 flex items-center justify-between text-[11px] text-ink-400">
        <span>峰值 {max.toFixed(1)}{unit}</span>
        <span className="tabular-nums text-ink-700">当前 {last.toFixed(1)}{unit}</span>
      </div>
    </div>
  );
}

export function RealtimeMonitor({
  points, window, onWindow, paused, onTogglePause, note,
}: {
  points: PerfMetricPoint[];
  window: string;
  onWindow: (value: string) => void;
  paused: boolean;
  onTogglePause: () => void;
  note?: string;
}) {
  const slice = points.slice(-Number(window));
  const series = [
    { label: "响应时间 平均(ms)", values: slice.map((p) => p.avgRt), color: "#2D5BFF", unit: "ms" },
    { label: "P95 响应时间(ms)", values: slice.map((p) => p.p95Rt), color: "#7C3AED", unit: "ms" },
    { label: "TPS", values: slice.map((p) => p.tps), color: "#059669", unit: "" },
    { label: "错误率(%)", values: slice.map((p) => p.errorRate), color: "#E11D48", unit: "%" },
    { label: "活跃并发", values: slice.map((p) => p.vus), color: "#F59E0B", unit: "" },
  ];

  return (
    <Card
      title="实时监控"
      extra={
        <div className="flex items-center gap-2">
          <Select opts={[{ value: "30", label: "近 30 点" }, { value: "60", label: "近 60 点" },
            { value: "180", label: "近 180 点" }]} value={window} onChange={(e) => onWindow(e.target.value)} />
          <button onClick={onTogglePause} className="text-[12px] text-brand-600">
            {paused ? "继续刷新" : "暂停刷新"}
          </button>
        </div>
      }
    >
      {note && <div className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-[11px] text-amber-700">{note}</div>}
      {slice.length === 0 ? (
        <Empty text="还没有采集到指标" />
      ) : (
        <div className="grid grid-cols-2 gap-4 md:grid-cols-3">
          {series.map((item) => (
            <div key={item.label}>
              <div className="mb-1 text-[11px] font-medium text-ink-600">{item.label}</div>
              <Sparkline values={item.values} color={item.color} unit={item.unit} />
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
