import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { runtimeApi } from "@/api/runtime";
import { projectHttp } from "@/api/http";
import type { EvaluationDataset, KnowledgeBase, RetrievalEvaluationRun, RuntimeRun } from "@/api/types";
import { Btn, Card, Field, Select, Stat, Table, Tag } from "@/components/ui";
import { downloadText } from "@/lib/download";

const terminal = new Set(["completed", "failed", "cancelled", "rejected"]);
const labels: Record<string, string> = { queued: "排队中", running: "评测中", completed: "评测完成", failed: "运行失败", cancelled: "已取消" };
export function QualityEvaluations({ pid, canEdit }: { pid: string; canEdit: boolean }) {
  const [search, setSearch] = useSearchParams();
  const selected = search.get("run") ?? "";
  const [datasets, setDatasets] = useState<EvaluationDataset[]>([]);
  const [libraries, setLibraries] = useState<KnowledgeBase[]>([]);
  const [runs, setRuns] = useState<RuntimeRun[]>([]);
  const kbId = search.get("kb") ?? "";
  function setKbId(id: string) { setSearch(current => { const next = new URLSearchParams(current); next.set("kb", id); return next; }); }
  const [detail, setDetail] = useState<RetrievalEvaluationRun | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const key = useRef(crypto.randomUUID());
  const prepareKey = useRef(crypto.randomUUID());
  const scope = useRef({ pid, selected }); scope.current = { pid, selected };
  const reload = useCallback(async () => {
    const api = runtimeApi(pid);
    const [catalog, kbs, history, run] = await Promise.all([
      api.datasets(), projectHttp(pid).get<KnowledgeBase[]>("/knowledge"), api.runs(), selected ? api.evaluation(selected) : null,
    ]);
    if (scope.current.pid !== pid || scope.current.selected !== selected) return;
    setDatasets(catalog); setLibraries(kbs); setRuns(history.filter(r => "kind" in r.environment && r.environment.kind === "retrieval-evaluation"));
    setDetail(run);
  }, [pid, selected]);
  useEffect(() => {
    let active = true;
    const tick = () => { if (active) void reload().catch(e => setError(String(e))); };
    tick(); const timer = window.setInterval(tick, 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [reload]);
  const dataset = datasets[0];
  const library = libraries.find(k => k.id === kbId);
  const output = detail?.output;
  const metrics = output?.metrics;
  async function act(fn: () => Promise<void>) {
    setBusy(true); setError(""); setMessage("");
    try { await fn(); await reload(); }
    catch (e) { setError(e instanceof Error ? e.message : "评测操作失败"); }
    finally { setBusy(false); }
  }
  function selectRun(id: string) { setDetail(null); setSearch(current => { const next = new URLSearchParams(current); next.set("run", id); return next; }); }
  return <div className="space-y-4">
    <Card title="固定检索评测">
      <p className="text-sm text-ink-600">使用固定合成语料检查混合检索，评分由确定性计算完成。当前指标只衡量检索命中，不代表答案事实准确率、商城业务正确率或生产认证。</p>
      {error && <p className="mt-3 text-sm text-rose-700" role="alert">{error}</p>}
      {message && <p className="mt-3 text-sm" role="status">{message}</p>}
      {dataset ? <div className="mt-4 space-y-3">
        <p className="text-sm break-all">数据集：{dataset.version} · {dataset.documents} 份文档 / {dataset.queries} 条查询</p>
        <p className="text-sm">固定门槛：Recall@{dataset.topK} ≥ {dataset.thresholds.recallAtK}，MRR@{dataset.topK} ≥ {dataset.thresholds.mrrAtK}</p>
        <div className="flex flex-wrap gap-2">
          <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => {
            const result = await runtimeApi(pid).prepareDataset(dataset.version, prepareKey.current);
            setKbId(result.kbId); key.current = crypto.randomUUID(); prepareKey.current = crypto.randomUUID();
            setMessage(`实验语料已准备，索引任务 ${result.indexTaskId} 已入队。索引发布后可开始评测。`);
          })}>准备独立实验知识库</Btn>
          <Link className="text-sm text-brand-600 self-center" to={`/project/${pid}/tasks`}>查看索引任务与进度</Link>
        </div>
        <Field label="实验知识库" hint="可选择之前准备的固定语料知识库；内容不匹配或索引未发布会拒绝执行。">
          <Select value={kbId} onChange={e => { setKbId(e.target.value); key.current = crypto.randomUUID(); }} className="w-full"
            opts={[{ value: "", label: "请选择知识库" }, ...libraries.map(k => ({ value: k.id, label: `${k.name} · ${k.vectorStatus === "indexed" ? "索引已发布" : "等待索引"}` }))]} />
        </Field>
        <Btn disabled={!canEdit || busy || library?.vectorStatus !== "indexed"} onClick={() => void act(async () => {
          const run = await runtimeApi(pid).evaluate(dataset.version, kbId, key.current); key.current = crypto.randomUUID();
          selectRun(run.id); setMessage("评测已入队；逐条证据由独立 Worker 保存。");
        })}>开始固定评测</Btn>
        {!canEdit && <p className="text-sm text-ink-500">当前权限可以查看结果；准备语料和执行需要项目开发者权限。</p>}
      </div> : <p className="mt-3" role="status">正在加载固定评测集…</p>}
    </Card>
    <Card title="评测历史">
      {runs.length ? <Table cols={["运行", "状态", "结论", "创建时间"]} rows={runs.map(r => [r.id, labels[r.status] ?? r.status, r.output.verdict === "pass" ? "达到门槛" : r.output.verdict === "block" ? "未达门槛" : "尚无结论", new Date(r.createdAt).toLocaleString()])}
        actions={i => <Btn v="ghost" onClick={() => selectRun(runs[i].id)}>查看报告</Btn>} /> : <p className="text-sm text-ink-500">尚未提交固定检索评测。</p>}
    </Card>
    {detail && <Card title="评测报告" extra={<Tag t={labels[detail.status] ?? detail.status} />}>
      <p className="text-xs break-all">运行：{detail.id}</p>
      {detail.error && <p className="mt-2 text-sm text-rose-700" role="alert">{detail.error}</p>}
      {!terminal.has(detail.status) && <p className="mt-2 text-sm" role="status">{labels[detail.status]}，已保存 {detail.artifacts?.filter(a => a.kind === "evaluation-query").length ?? 0} 条查询证据。取消会在当前模型请求结束后的检查点生效。</p>}
      <div className="flex flex-wrap gap-2 mt-3">
        {!terminal.has(detail.status) && <Btn v="danger" disabled={!canEdit || busy} onClick={() => void act(async () => { await runtimeApi(pid).cancel(detail.id); setMessage("已请求取消，等待执行器确认。"); })}>请求取消评测</Btn>}
        {terminal.has(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const run = await runtimeApi(pid).retry(detail.id); selectRun(run.id); })}>按冻结输入复验</Btn>}
        <Btn v="ghost" onClick={() => downloadText(`${detail.id}-evaluation.json`, JSON.stringify(detail, null, 2))}>导出报告与证据</Btn>
      </div>
      {metrics && <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-4">
        <Stat label={`Recall@${output?.topK}`} value={metrics.recallAtK.toFixed(3)} />
        <Stat label={`MRR@${output?.topK}`} value={metrics.mrrAtK.toFixed(3)} />
        <Stat label="完成查询" value={`${output?.executed} / ${output?.planned}`} />
        <Stat label="门槛结论" value={output?.verdict === "pass" ? "达到门槛" : "未达门槛"} />
      </div>}
      {output?.snapshot && <div className="text-xs mt-4 space-y-1 break-all">
        <p>模型：{output.snapshot.model} · 索引：{output.snapshot.indexId}</p>
        <p>数据集 SHA256：{output.datasetSha256}</p><p>来源 SHA256：{output.snapshot.sourceHash}</p>
      </div>}
      {!!output?.results?.length && <div className="mt-4"><Table cols={["查询", "期望来源", "实际排序", "Recall", "倒数排名", "耗时"]}
        rows={output.results.map(r => [r.query, r.expected.join("、"), r.actual.join(" → ") || "无命中", r.recall.toFixed(3), r.reciprocalRank.toFixed(3), `${r.durationMs}ms`])} /></div>}
      <details className="mt-4"><summary className="cursor-pointer text-sm">原始步骤与制品证据</summary><pre className="text-xs overflow-auto max-h-96 mt-2">{JSON.stringify(detail, null, 2)}</pre></details>
    </Card>}
  </div>;
}
