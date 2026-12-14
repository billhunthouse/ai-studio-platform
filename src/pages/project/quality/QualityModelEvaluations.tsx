import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { runtimeApi } from "@/api/runtime";
import type { ModelEvaluationDataset, ModelEvaluationRun, RuntimeRun } from "@/api/types";
import { Btn, Card, Stat, Table, Tag } from "@/components/ui";
import { downloadText } from "@/lib/download";

const terminal = new Set(["completed", "failed", "cancelled", "rejected"]);
const labels: Record<string, string> = { queued: "排队中", running: "模型评测中", completed: "评测完成", failed: "运行失败", cancelled: "已取消" };
export function QualityModelEvaluations({ pid, canEdit }: { pid: string; canEdit: boolean }) {
  const [search, setSearch] = useSearchParams(); const selected = search.get("run") ?? "";
  const [dataset, setDataset] = useState<ModelEvaluationDataset | null>(null);
  const [runs, setRuns] = useState<RuntimeRun[]>([]);
  const [detail, setDetail] = useState<ModelEvaluationRun | null>(null);
  const [busy, setBusy] = useState(false); const [error, setError] = useState("");
  const key = useRef(crypto.randomUUID());
  const scope = useRef({ pid, selected }); scope.current = { pid, selected };
  const reload = useCallback(async () => {
    const api = runtimeApi(pid);
    const [catalog, history, run] = await Promise.all([api.modelDataset(), api.runs(), selected ? api.modelEvaluation(selected) : null]);
    if (scope.current.pid !== pid || scope.current.selected !== selected) return;
    setDataset(catalog); setRuns(history.filter(r => "kind" in r.environment && r.environment.kind === "model-semantic-evaluation"));
    setDetail(run);
  }, [pid, selected]);
  useEffect(() => {
    let active = true;
    const tick = () => { if (active) void reload().catch(e => setError(String(e))); };
    tick(); const timer = window.setInterval(tick, 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [reload]);
  async function act(fn: () => Promise<void>) {
    setBusy(true); setError("");
    try { await fn(); await reload(); }
    catch (e) { setError(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  }
  function selectRun(id: string) { setDetail(null); setSearch({ run: id }); }
  const report = detail?.output;
  return <div className="space-y-4">
    <Card title="模型语义评测">
      <p className="text-sm text-ink-600">使用生产需求分析与测试设计提示词，真实调用本地模型。检查端点、HTTP状态、字段、值类型、信息不足及不可信指令；固定期望只由评分器读取。</p>
      <p className="text-sm text-ink-600 mt-2">此实验不发起商城HTTP请求，也不执行生成脚本；通过仅表示达到这组用例设计门槛。</p>
      {error && <p className="text-sm text-rose-700 mt-3" role="alert">{error}</p>}
      {dataset && <div className="space-y-3 mt-3">
        <p className="text-sm break-all">{dataset.version} · {dataset.scenarios}个场景 · 固定通过率门槛 {dataset.thresholds.scenarioPassRate * 100}%</p>
        <p className="text-xs text-ink-500">每个场景最多两次模型调用，可能需要数分钟。可在任务中心跟踪或取消，失败场景会保留实际模型输出。</p>
        <Btn disabled={!canEdit || busy} onClick={() => void act(async () => {
          const run = await runtimeApi(pid).evaluateModel(dataset.version, key.current); key.current = crypto.randomUUID(); selectRun(run.id);
        })}>运行固定模型评测</Btn>
        {!canEdit && <p className="text-sm">当前权限仅可查看报告。</p>}
      </div>}
    </Card>
    <Card title="模型评测历史">
      <Table cols={["运行", "状态", "质量结论", "创建时间"]} rows={runs.map(r => [r.id, labels[r.status] ?? r.status, r.output.verdict === "pass" ? "达到门槛" : r.output.verdict === "block" ? "未达门槛" : "暂无结论", new Date(r.createdAt).toLocaleString()])}
        actions={i => <Btn v="ghost" onClick={() => selectRun(runs[i].id)}>查看模型报告</Btn>} />
    </Card>
    {detail && <Card title="模型评测报告" extra={<Tag t={labels[detail.status] ?? detail.status} />}>
      <p className="text-xs break-all">运行：{detail.id}</p>
      {detail.error && <p role="alert" className="text-sm text-rose-700 mt-2">{detail.error}</p>}
      {!terminal.has(detail.status) && <p role="status" className="text-sm mt-2">已保存 {detail.artifacts?.filter(a => a.kind === "semantic-scenario").length ?? 0} 个场景。取消将在当前模型请求结束后的检查点确认。</p>}
      <div className="flex flex-wrap gap-2 mt-3">
        {!terminal.has(detail.status) && <Btn v="danger" disabled={!canEdit || busy} onClick={() => void act(async () => { await runtimeApi(pid).cancel(detail.id); })}>取消模型评测</Btn>}
        {terminal.has(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const run = await runtimeApi(pid).retry(detail.id); selectRun(run.id); })}>按冻结输入复验模型</Btn>}
        <Btn v="ghost" onClick={() => downloadText(`${detail.id}-model-evaluation.json`, JSON.stringify(detail, null, 2))}>导出模型报告</Btn>
      </div>
      {report?.metrics && <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-4">
        <Stat label="场景通过率" value={`${(report.metrics.scenarioPassRate * 100).toFixed(1)}%`} />
        <Stat label="完成场景" value={`${report.executed} / ${report.planned}`} />
        <Stat label="模型调用" value={report.usage?.calls ?? 0} />
        <Stat label="门槛结论" value={report.verdict === "pass" ? "达到门槛" : "未达门槛"} />
      </div>}
      {report?.modelSnapshot && <div className="text-xs break-all space-y-1 mt-4">
        <p>模型：{report.modelSnapshot.model} · 摘要：{report.modelSnapshot.modelDigest}</p>
        <p>输入Token：{report.usage?.inputTokens ?? "服务未提供"} · 输出Token：{report.usage?.outputTokens ?? "服务未提供"}</p>
        <p>数据集SHA256：{report.datasetSha256}</p>
        <p>模型摘要为调用前后观察值，不代表可变标签已被原子锁定。</p>
      </div>}
      <div className="space-y-3 mt-4">{report?.results?.map(r => <details key={r.id} className="border border-line rounded-lg p-3">
        <summary className="cursor-pointer text-sm">{r.title} · {r.passed ? "通过" : "未通过"} · {(r.durationMs / 1000).toFixed(1)}秒</summary>
        <ul className="list-disc pl-5 mt-2 text-sm">{r.checks.map(c => <li key={c.name}>{c.passed ? "通过" : "未通过"}：{c.name}{c.detail ? ` · ${c.detail}` : ""}</li>)}</ul>
        <pre className="text-xs overflow-auto max-h-96 mt-3">{JSON.stringify({ actual: r.actual, expected: r.expected, calls: r.modelCalls }, null, 2)}</pre>
      </details>)}</div>
      <details className="mt-4"><summary className="cursor-pointer text-sm">全部原始证据</summary><pre className="text-xs overflow-auto max-h-96 mt-2">{JSON.stringify(detail, null, 2)}</pre></details>
    </Card>}
  </div>;
}
