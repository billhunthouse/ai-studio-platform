import type { AgentEvalCase } from "@/api/types";
import { Tag } from "@/components/ui";
import { AgentTraceTimeline } from "./AgentTraceTimeline";
import { EVAL_LABELS, evaluationTone } from "./agentEvaluationView";
import { AgentMetricView } from "./AgentMetricView";

export function AgentCaseDetail({ item }: { item: AgentEvalCase }) {
  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><div><b className="text-sm">{item.title}</b><p className="text-xs text-ink-500">{item.id} · {item.level}</p></div><Tag t={EVAL_LABELS[item.status] || item.status} c={evaluationTone(item.status)} /></div>
    <div className="space-y-2">{item.checks.map((check, index) => <div key={index} className="rounded border border-line p-3 text-xs">
      <div className="flex flex-wrap items-center gap-2"><Tag t={EVAL_LABELS[check.status] || check.status} c={evaluationTone(check.status)} /><b>{check.name}</b><span className="text-ink-400">{check.method === "human" ? "人工评审" : check.method === "model" ? "模型评审" : "确定性断言"}</span></div>
      {check.detail && <p className="mt-2 whitespace-pre-wrap break-words text-ink-600">{check.detail}</p>}
    </div>)}</div>
    {Object.keys(item.metrics).length > 0 && <div className="grid grid-cols-2 gap-2">{Object.entries(item.metrics).map(([key, value]) => <AgentMetricView key={key} name={key} metric={value} />)}</div>}
    {item.response && <div><p className="mb-2 text-xs text-ink-500">被测对象回答 · {item.response.agent_type} · {item.response.status}</p><p className="whitespace-pre-wrap rounded border border-line p-3 text-sm leading-6">{item.response.answer}</p></div>}
    <p className="text-xs text-ink-400">{item.attempted === false ? "未发起被测调用 · " : ""}用例耗时 {item.durationMs} ms</p>
    <AgentTraceTimeline trace={item.trace} />
  </div>;
}
