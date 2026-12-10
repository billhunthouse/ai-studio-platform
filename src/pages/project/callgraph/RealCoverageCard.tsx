import { useEffect, useState } from "react";
import { tasksApi } from "@/api";
import { testRunsApi } from "@/api/test-runs";
import type { TestRun, TestRunConfig } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

const STATUS: Record<string, { label: string; color: "green" | "red" | "amber" | "gray" }> = {
  passed: { label: "通过", color: "green" },
  failed: { label: "失败", color: "red" },
  "env-issue": { label: "环境缺失（不算代码失败）", color: "amber" },
  timeout: { label: "超时", color: "amber" },
  "no-tests": { label: "没有测试", color: "gray" },
};

/**
 * 真实单测运行与行覆盖率（对照代码分析手册 4.2）。
 * 与静态估算严格分开：默认关闭，需项目负责人开启（运行会执行仓库里的代码）。
 */
export function RealCoverageCard({ repoId }: { repoId: string }) {
  const { toast, setDockOpen } = useApp();
  const [config, setConfig] = useState<TestRunConfig | null>(null);
  const [run, setRun] = useState<TestRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState(false);

  const reload = async () => {
    try {
      setConfig(await testRunsApi.config());
      const latest = await testRunsApi.latest(repoId);
      setRun(latest.ready ? latest : null);
    } catch {
      /* 忽略：卡片降级显示 */
    }
  };

  useEffect(() => { void reload(); }, [repoId]); // eslint-disable-line react-hooks/exhaustive-deps

  const toggle = async () => {
    if (!config) return;
    const next = !config.enabled;
    if (next && !window.confirm(
      "开启后，平台会在**临时副本**中执行该仓库的单元测试（含仓库代码与依赖脚本），环境变量已清洗、带超时限制。\n\n仅建议对信任的仓库开启。确定开启？")) return;
    try {
      setConfig(await testRunsApi.saveConfig({ enabled: next, runner: config.runner, timeoutSeconds: config.timeoutSeconds }));
      toast(next ? "已开启真实单测运行" : "已关闭真实单测运行");
    } catch (err) {
      toast(err instanceof Error ? err.message : "保存失败");
    }
  };

  const runNow = async () => {
    if (!repoId) { toast("请先选择仓库"); return; }
    setBusy(true);
    setDockOpen(true);
    try {
      const task = await testRunsApi.run(repoId);
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") toast(`运行完成：${final.result ?? ""}`);
      else toast(`运行未完成：${final.result ?? final.status}`);
      await reload();
    } catch (err) {
      toast(err instanceof Error ? err.message : "运行失败");
    } finally {
      setBusy(false);
    }
  };

  const status = run ? STATUS[run.status] ?? { label: run.status, color: "gray" as const } : null;

  return (
    <Card
      title="测试覆盖（真实运行）"
      extra={
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">支持 pytest / Maven（自动识别） · 与静态估算分开</span>
          <Btn v={config?.enabled ? "ghost" : "secondary"} size="sm" onClick={() => void toggle()}>
            {config?.enabled ? "已开启（点此关闭）" : "未开启（点此开启）"}
          </Btn>
          <Btn v="primary" size="sm" disabled={busy || !config?.enabled || !repoId}
            onClick={() => void runNow()}>{busy ? "运行中…" : run ? "重新运行" : "运行单元测试"}</Btn>
        </div>
      }
    >
      {!config?.enabled && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/50 p-3 text-[11px] text-amber-700">
          真实运行默认关闭：打开后会执行仓库里的测试代码与依赖脚本。平台只在临时副本中运行、清洗环境变量、限制超时，
          但请只对信任的仓库开启。Python 仓库用 pytest，Java 仓库用 Maven（surefire / JaCoCo）；暂不支持 Node/jest。
        </div>
      )}

      {config?.enabled && !run && (
        <div className="px-2 py-4 text-center text-xs text-ink-400">尚未运行：点击右上角「运行单元测试」</div>
      )}

      {run && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-2 text-[11px]">
            <Tag t={status!.label} c={status!.color} dot={false} />
            <span className="text-ink-500">{run.repoName} · {run.finishedAt} · 耗时 {run.durationSeconds}s</span>
            <span className="text-ink-500">
              通过 {run.counts.passed} / 失败 {run.counts.failed} / 错误 {run.counts.errors} / 跳过 {run.counts.skipped}
            </span>
            <span className="ml-auto text-ink-700">
              真实行覆盖率 <b>{run.coverage.percent}%</b>
              <span className="text-ink-400">（{run.coverage.coveredLines}/{run.coverage.statements} 行）</span>
            </span>
            <Btn v="ghost" size="sm" onClick={() => setDetail(true)}>查看输出</Btn>
          </div>

          {run.runtime && (
            <div className="rounded border border-sky-200 bg-sky-50/40 p-2 text-[11px] text-sky-700">
              运行时调用 {run.runtime.observed} 条，补图新增边 {run.runtime.addedEdges ?? 0} 条
              {run.runtime.runtimeOnlyNodes ? `，运行时才发现函数 ${run.runtime.runtimeOnlyNodes} 个` : ""}
              {run.runtime.error ? `（补图失败：${run.runtime.error}）` : ""}
              <span className="text-sky-500">—— 静态分析看不到的动态调用已补进调用图，标为「运行时」</span>
            </div>
          )}

          {run.envIssues.length > 0 && (
            <div className="rounded border border-amber-200 bg-amber-50/40 p-2 text-[11px] text-amber-700">
              环境问题：{run.envIssues.join("；")}。这类失败记为「环境缺失」，不算被测代码的问题。
            </div>
          )}

          {run.coverage.files.length > 0 && (
            <div>
              <div className="mb-1.5 text-xs font-medium">按文件覆盖率（低 → 高，前 10）</div>
              <div className="space-y-1">
                {run.coverage.files.slice(0, 10).map((f) => (
                  <div key={f.file} className="flex items-center gap-2 text-[11px]">
                    <span className="w-64 truncate font-mono text-ink-600" title={f.file}>{f.file}</span>
                    <div className="h-1.5 w-40 rounded bg-ink-100">
                      <div className="h-1.5 rounded bg-emerald-500" style={{ width: `${Math.min(100, f.percent)}%` }} />
                    </div>
                    <span className="text-ink-500">{f.percent}% · {f.covered}/{f.statements}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="text-[10px] text-ink-400">
            真实结果来自在临时副本中执行 pytest（pytest-cov）或 Maven（surefire / JaCoCo）；静态估算按调用关系推算，
            两者不可直接比较，这里只展示真实执行结果。
          </div>
        </div>
      )}

      <DetailDrawer open={detail} title="单测运行输出（尾部）" onClose={() => setDetail(false)}
        fields={run ? [
          { label: "状态", value: <Tag t={status!.label} c={status!.color} dot={false} /> },
          { label: "仓库", value: run.repoName },
          { label: "时间", value: run.finishedAt },
        ] : []}>
        {run && (
          <pre className="max-h-[480px] overflow-auto rounded bg-slate-900 p-3 text-[11px] text-emerald-300 whitespace-pre-wrap">
            {run.outputTail || "（无输出）"}
          </pre>
        )}
      </DetailDrawer>
    </Card>
  );
}