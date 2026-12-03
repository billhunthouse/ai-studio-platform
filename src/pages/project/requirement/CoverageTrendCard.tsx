import { useMemo, useState } from "react";
import { prdApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input } from "@/components/ui";

/** 覆盖率趋势：需求覆盖率折线（最近 30 点）+ 阈值告警 */
export function CoverageTrendCard() {
  const { toast } = useApp();
  const { data, reload } = useAsync(() => prdApi.coverageTrend().catch(() => null), [], null);
  const [threshold, setThreshold] = useState("");
  const [saving, setSaving] = useState(false);

  const points = useMemo(() => (data?.items ?? []).slice(-30), [data]);
  const latest = data?.latest;
  const alert = data?.threshold != null && latest && latest.requirementCoverage < data.threshold;

  // 简易折线：宽度自适应，Y 轴 0~100
  const W = 560;
  const H = 120;
  const path = useMemo(() => {
    if (points.length < 2) return "";
    return points.map((p, i) => {
      const x = (i / (points.length - 1)) * (W - 24) + 12;
      const y = H - 12 - (Math.max(0, Math.min(100, p.requirementCoverage)) / 100) * (H - 24);
      return `${i === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`;
    }).join(" ");
  }, [points]);

  const save = async () => {
    setSaving(true);
    try {
      const v = threshold.trim() === "" ? null : Number(threshold);
      if (v !== null && (Number.isNaN(v) || v < 0 || v > 100)) { toast("阈值需在 0~100 之间"); return; }
      await prdApi.setCoverageThreshold(v);
      reload();
      toast(v === null ? "已关闭覆盖率告警" : `阈值已设为 ${v}%`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Card title="覆盖率趋势"
      extra={<div className="flex items-center gap-2">
        <span className="text-[10px] text-ink-400">阈值</span>
        <Input className="h-7 w-16 text-[11px]" placeholder={data?.threshold != null ? String(data.threshold) : "未设"}
          value={threshold} onChange={(e) => setThreshold(e.target.value)} />
        <Btn v="secondary" size="sm" loading={saving} onClick={() => void save()}>保存</Btn>
        <Btn v="ghost" size="sm" onClick={() => void prdApi.coverageSnapshot().then((r) => { reload(); toast(r.alert?.message ?? "已采集快照"); })}>
          采集快照
        </Btn>
      </div>}>
      {alert && (
        <div className="mb-3 rounded-lg border border-rose-200 bg-rose-50/60 px-3 py-2 text-[11px] text-rose-700">
          需求覆盖率 {latest!.requirementCoverage}% 低于阈值 {data!.threshold}% —— 优先补齐 P0 需求的关联用例
        </div>
      )}
      {points.length < 2 ? (
        <Empty text="趋势需要至少 2 个快照：套件执行 / 接口用例自检后会自动记录，也可点「采集快照」" />
      ) : (
        <>
          <svg viewBox={`0 0 ${W} ${H}`} className="w-full">
            {[0, 25, 50, 75, 100].map((v) => {
              const y = H - 12 - (v / 100) * (H - 24);
              return (
                <g key={v}>
                  <line x1={12} x2={W - 12} y1={y} y2={y} stroke="#eef2f7" strokeWidth={1} />
                  <text x={2} y={y + 3} fontSize={8} fill="#94a3b8">{v}</text>
                </g>
              );
            })}
            {data?.threshold != null && (
              <line x1={12} x2={W - 12}
                y1={H - 12 - (Math.max(0, Math.min(100, data.threshold)) / 100) * (H - 24)}
                y2={H - 12 - (Math.max(0, Math.min(100, data.threshold)) / 100) * (H - 24)}
                stroke="#f43f5e" strokeDasharray="4 3" strokeWidth={1} />
            )}
            <path d={path} fill="none" stroke="#4f46e5" strokeWidth={1.6} />
            {points.map((p, i) => {
              const x = (i / (points.length - 1)) * (W - 24) + 12;
              const y = H - 12 - (Math.max(0, Math.min(100, p.requirementCoverage)) / 100) * (H - 24);
              return <circle key={p.at + i} cx={x} cy={y} r={2.2} fill="#4f46e5"><title>{`${p.at} · ${p.trigger}\n需求覆盖 ${p.requirementCoverage}% · 用例通过率 ${p.casePassRate}%`}</title></circle>;
            })}
          </svg>
          <div className="mt-1 flex justify-between text-[10px] text-ink-400">
            <span>{points[0]?.at}</span>
            <span>需求覆盖率 {latest?.requirementCoverage ?? "-"}% · 用例通过率 {latest?.casePassRate ?? "-"}%</span>
            <span>{points[points.length - 1]?.at}</span>
          </div>
        </>
      )}
    </Card>
  );
}
