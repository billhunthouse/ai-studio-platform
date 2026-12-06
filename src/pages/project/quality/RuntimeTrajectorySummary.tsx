import type { RuntimeRun } from "@/api/types";
import { Tag } from "@/components/ui";

export function RuntimeTrajectorySummary({ run }: { run: RuntimeRun }) {
  const artifact = run.artifacts?.filter(a => a.kind === "trajectory-audit").at(-1);
  if (!artifact) return null;
  const report = artifact.content;
  const checks = Array.isArray(report.checks) ? report.checks.filter((c): c is { name: string; passed: boolean } =>
    !!c && typeof c === "object" && typeof c.name === "string" && typeof c.passed === "boolean") : [];
  return <section aria-label="执行轨迹审计结果" className="rounded-lg border border-line p-4 space-y-3">
    <div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold text-sm">执行轨迹审计</h3>
      <Tag t={report.verdict === "pass" ? "轨迹核验通过" : "轨迹核验未通过"} c={report.verdict === "pass" ? "green" : "red"} />
      <span className="text-sm">业务质量：{report.qualityVerdict === "pass" ? "通过" : report.qualityVerdict === "block" ? "阻断" : "尚无结论"}</span>
    </div>
    <p className="text-xs text-ink-500">核对本次运行的持久轨迹和当前证据文件。轨迹完整不代表业务质量通过；证据变化后应重新审计。</p>
    <ul className="grid gap-2 md:grid-cols-2 text-sm">{checks.map(c => <li key={c.name} className="flex gap-2 items-start"><Tag t={c.passed ? "通过" : "未通过"} c={c.passed ? "green" : "red"} /><span>{c.name}</span></li>)}</ul>
    <p className="text-xs break-all">检查时间：{String(report.checkedAt ?? "-")} · 输入快照：{String(report.sourceSnapshotSha256 ?? "-")}</p>
  </section>;
}
