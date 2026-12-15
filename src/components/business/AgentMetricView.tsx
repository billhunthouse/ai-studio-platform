import type { AgentMetric } from "@/api/types";

export function AgentMetricView({ name, metric }: { name: string; metric: number | null | AgentMetric }) {
  const measured = typeof metric === "object" && metric !== null ? metric : null;
  const value = measured ? measured.value : metric;
  const display = typeof value === "number" && Number.isFinite(value) ? String(Math.round(value * 1000) / 1000) : "未测得";
  return <div className="rounded border border-line bg-ink-50/40 p-3">
    <p className="break-words text-xs text-ink-500">{name}</p><p className="mt-1 text-lg font-semibold">{display}</p>
    {measured && <>
      <p className="mt-1 text-[11px] text-ink-500">有效 {measured.measured} / 适用 {measured.eligible} · 缺失 {measured.missing} · 覆盖 {measured.coverage == null ? "未测得" : `${Math.round(measured.coverage * 100)}%`}</p>
      <details className="mt-2 text-[11px]"><summary className="cursor-pointer text-brand-600">计算口径与排除原因</summary>
        <p className="mt-2">{measured.definition}</p>
        <p>分子 {measured.numerator ?? "不适用"} · 分母 {measured.denominator}</p>
        {measured.exclusions.length > 0 && <pre className="mt-1 max-h-36 overflow-auto whitespace-pre-wrap break-words">{JSON.stringify(measured.exclusions, null, 2)}</pre>}
      </details>
    </>}
  </div>;
}
