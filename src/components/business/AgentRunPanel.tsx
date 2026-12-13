import { useEffect, useMemo, useState } from "react";
import { agentEvalApi } from "@/api";
import type { AgentEvalRun } from "@/api/types";
import { Btn, Card, Empty, Table, Tag } from "@/components/ui";
import { AgentCaseDetail } from "./AgentCaseDetail";
import { AGENT_TERMINAL, EVAL_LABELS, evaluationTone, evaluationVerdict } from "./agentEvaluationView";
import { AgentMetricView } from "./AgentMetricView";
import { AgentReviewPanel } from "./AgentReviewPanel";

export function AgentRunPanel({ pid, selectedId, onSelect, refresh, canReview, canRun, onRegression }: { pid: string; selectedId: string; onSelect: (id: string) => void; refresh: number; canReview: boolean; canRun: boolean; onRegression: (id: string) => void }) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const [runs, setRuns] = useState<AgentEvalRun[]>([]);
  const [detail, setDetail] = useState<AgentEvalRun | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [selectedCase, setSelectedCase] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    setError(""); setLoading(true); setDetail(null); setSelectedCase("");
    async function load() {
      try {
        const items = await api.runs();
        const target = selectedId || items[0]?.id;
        const current = target ? await api.run(target) : null;
        if (!alive) return;
        setRuns(items); setDetail(current); setError("");
        if (items.some(item => !AGENT_TERMINAL.has(item.status)) || current && !AGENT_TERMINAL.has(current.status)) timer = setTimeout(() => void load(), 3000);
      } catch (e) { if (alive) setError(e instanceof Error ? e.message : "加载测评运行失败"); }
      finally { if (alive) setLoading(false); }
    }
    void load();
    return () => { alive = false; clearTimeout(timer); };
  }, [api, selectedId, revision, refresh]);
  const report = detail?.output;
  const selected = report?.results?.find(item => item.id === selectedCase) ?? report?.results?.[0];
  return <div className="space-y-4">
    {error && <Card><p role="alert" className="text-sm text-red-600">{error}</p><Btn className="mt-2" v="secondary" onClick={() => setRevision(value => value + 1)}>重试加载</Btn></Card>}
    <Card title="平台测评运行记录" extra={<Btn v="ghost" size="sm" disabled={loading} onClick={() => setRevision(value => value + 1)}>刷新记录</Btn>}>
      <Table loading={loading} cols={["运行", "创建时间", "任务状态", "测评结论", "执行数量"]} rows={runs.map(run => [
        <span className="break-all font-mono text-[11px]">{run.id}</span>, run.createdAt ? new Date(run.createdAt).toLocaleString() : "—",
        EVAL_LABELS[run.status] || run.status, <Tag t={EVAL_LABELS[evaluationVerdict(run)] || evaluationVerdict(run)} c={evaluationTone(evaluationVerdict(run))} />,
        `${run.output.executed ?? 0} / ${run.output.planned ?? "—"}`,
      ])} onRowClick={index => onSelect(runs[index].id)} empty="暂无独立测评运行，先创建测评任务" />
    </Card>
    {detail && <>
      <Card title="独立测评报告" extra={<Tag t={EVAL_LABELS[evaluationVerdict(detail)] || evaluationVerdict(detail)} c={evaluationTone(evaluationVerdict(detail))} />}>
        <p className="break-all text-xs text-ink-500">{detail.id} · 数据集 {report?.datasetVersion || "待执行"}</p>
        {detail.error && <p role="alert" className="mt-3 whitespace-pre-wrap text-sm text-red-600">{detail.error}</p>}
        {!AGENT_TERMINAL.has(detail.status) && <p className="mt-3 text-sm">任务{EVAL_LABELS[detail.status] || detail.status}，后台正在保存逐例证据。{detail.stage && `当前阶段：${detail.stage}`}</p>}
        {report?.datasetSha256 && <p className="mt-2 break-all font-mono text-[10px] text-ink-400">SHA256 {report.datasetSha256}</p>}
        {!!report?.limitations?.length && <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-amber-700">{report.limitations.map((item, index) => <li key={index}>{item}</li>)}</ul>}
        {!!report?.metrics && <div className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">{Object.entries(report.metrics).map(([key, value]) => <AgentMetricView key={key} name={key} metric={value} />)}</div>}
        {report?.rootCauses != null && <details className="mt-3 text-xs"><summary className="cursor-pointer">根因与下游未执行说明</summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap">{JSON.stringify(report.rootCauses, null, 2)}</pre></details>}
        {report?.snapshot && <details className="mt-3 text-xs"><summary className="cursor-pointer">冻结的目标、模型、知识与评测策略</summary><pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(report.snapshot, null, 2)}</pre></details>}
        {report?.evidenceLevels != null && <details className="mt-3 text-xs"><summary className="cursor-pointer">独立证据等级与限制</summary><pre className="mt-2 whitespace-pre-wrap">{JSON.stringify(report.evidenceLevels, null, 2)}</pre></details>}
        {report?.repetitionStats != null && <details className="mt-3 text-xs"><summary className="cursor-pointer">重复采样与波动统计</summary><pre className="mt-2 whitespace-pre-wrap">{JSON.stringify(report.repetitionStats, null, 2)}</pre></details>}
        {canRun && AGENT_TERMINAL.has(detail.status) && <Btn v="secondary" size="sm" className="mt-3" onClick={() => onRegression(detail.id)}>以此运行建立回归</Btn>}
      </Card>
      {!!report?.results?.length && <div className="grid items-start gap-4 xl:grid-cols-2">
        <Card title="逐例断言"><Table cols={["层级", "用例", "结论"]} rows={report.results.map(item => [item.level, item.title, <Tag t={EVAL_LABELS[item.status] || item.status} c={evaluationTone(item.status)} />])} onRowClick={index => setSelectedCase(report.results![index].id)} /></Card>
        <Card title="实际结果与证据">{selected ? <AgentCaseDetail item={selected} /> : <Empty text="选择用例查看" />}</Card>
      </div>}
      {selected && <AgentReviewPanel key={`${detail.id}:${selected.id}`} pid={pid} run={detail} item={selected} canReview={canReview} onChanged={() => setRevision(value => value + 1)} />}
      {!!detail.artifacts?.length && <Card title="已保存证据"><div className="space-y-2">{detail.artifacts.map(item => <details key={item.id} className="rounded border border-line p-3 text-xs"><summary className="cursor-pointer">{item.name} · {item.kind}</summary><p className="mt-1 break-all font-mono text-[10px] text-ink-400">{item.sha256}</p><pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap break-all">{JSON.stringify(item.content, null, 2)}</pre></details>)}</div></Card>}
    </>}
  </div>;
}
