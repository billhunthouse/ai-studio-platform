import { useMemo, useRef, useState } from "react";
import { agentEvalApi } from "@/api";
import type { AgentEvalDataset, AgentEvalRun } from "@/api/types";
import { Btn, Card, Select, Tag } from "@/components/ui";

const LEVELS = ["L1 意图识别", "L2 RAG 知识", "L3 Agent 执行", "L4 业务结果", "L5 安全与稳定性"];
export function AgentEvalVerify({ pid, targetId, datasets, canRun, sourceRunId, onSubmitted }: {
  pid: string; targetId: string; datasets: AgentEvalDataset[]; canRun: boolean; sourceRunId?: string; onSubmitted: (run: AgentEvalRun) => void;
}) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const [selected, setSelected] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [repetitions, setRepetitions] = useState(1), [concurrency, setConcurrency] = useState(1);
  const attempt = useRef<{ fingerprint: string; key: string } | null>(null), busy = useRef(false);
  const dataset = datasets.find(item => item.id === selected) ?? datasets[0];
  async function run() {
    if (!canRun || !targetId || !dataset || busy.current) return;
    busy.current = true; setRunning(true); setError("");
    const fingerprint = JSON.stringify({ targetId, dataset: dataset.sha256, repetitions, concurrency, sourceRunId });
    if (attempt.current?.fingerprint !== fingerprint) attempt.current = { fingerprint, key: crypto.randomUUID() };
    try {
      const value = await api.evaluate({ targetId, datasetId: dataset.id, idempotencyKey: attempt.current.key, repetitions, concurrency, sourceRunId });
      attempt.current = null; onSubmitted(value);
    } catch (e) { setError(e instanceof Error ? e.message : "创建测评任务失败"); }
    finally { busy.current = false; setRunning(false); }
  }
  return <Card title="运行独立测评">
    <div className="space-y-4">
      <p className="text-sm text-ink-600">测试平台保存标准答案、断言和运行报告，向电商 Agent 发送用户任务，并独立核对模型、检索、工具轨迹和业务事实。</p>
      <div className="flex flex-wrap gap-2">{LEVELS.map(level => <Tag key={level} t={level} c="blue" />)}</div>
      <div className="flex flex-wrap items-center gap-3">
        <Select aria-label="Agent 测评数据集" value={dataset?.id ?? ""} disabled={running} opts={datasets.map(item => ({ value: item.id, label: `${item.title} · ${item.caseCount} 例` }))} onChange={e => { setSelected(e.target.value); attempt.current = null; }} />
        <Select aria-label="固定重复次数" value={String(repetitions)} disabled={running} opts={[1, 2, 3].map(n => ({ value: String(n), label: `重复 ${n} 次` }))} onChange={e => setRepetitions(Number(e.target.value))} />
        <Select aria-label="测评并发数" value={String(concurrency)} disabled={running} opts={[1, 2, 3].map(n => ({ value: String(n), label: `并发 ${n}` }))} onChange={e => setConcurrency(Number(e.target.value))} />
        <Btn disabled={!canRun || !targetId || !dataset || running} loading={running} onClick={() => void run()}>创建真实测评任务</Btn>
      </div>
      {dataset && <div className="space-y-1 text-xs text-ink-500"><p>划分 {dataset.split || "历史回归集"} · 状态 {dataset.status || "历史原始版本"} · 案例族 {dataset.familyCount ?? "未标注"} · 计划样本 {dataset.caseCount * repetitions}</p><p className="break-all">数据集版本 {dataset.version} · SHA256 {dataset.sha256}</p></div>}
      {sourceRunId && <p className="text-xs text-brand-600">回归来源：{sourceRunId}。此次生成新运行，不改原报告。</p>}
      {!datasets.length && <p className="text-xs text-amber-700">暂无可执行的数据集。</p>}
      {!canRun && <p className="text-xs text-amber-700">需要当前项目开发者或管理员权限发起测评。</p>}
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      <p className="text-xs leading-5 text-ink-500">任务在后台执行。缺少模型调用、引用证据或独立业务断言时，会标记失败或证据不足。模型评审与人工评审项单独展示。</p>
    </div>
  </Card>;
}
