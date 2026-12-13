import { useMemo, useState } from "react";
import { agentEvalApi } from "@/api";
import type { AgentEvalCase, AgentEvalRun, AgentReviewInput } from "@/api/types";
import { Btn, Card, Select, Tag, Textarea } from "@/components/ui";
import { EVAL_LABELS, evaluationTone } from "./agentEvaluationView";

export function AgentReviewPanel({ pid, run, item, canReview, onChanged }: {
  pid: string; run: AgentEvalRun; item: AgentEvalCase; canReview: boolean; onChanged: () => void;
}) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const [checkName, setCheckName] = useState(""), [decision, setDecision] = useState<AgentReviewInput["decision"]>("inconclusive");
  const [reason, setReason] = useState(""), [error, setError] = useState(""), [busy, setBusy] = useState(false);
  const artifact = run.artifacts?.find(value => value.kind === "agent-eval-case" && value.content.id === item.id);
  const reviews = (run.reviews ?? []).filter(value => value.caseId === item.id);
  const selected = item.checks.find(check => check.name === checkName) ?? item.checks.find(check => check.method === "human" || check.status === "inconclusive") ?? item.checks[0];
  async function submit() {
    if (!selected || !artifact || !canReview || busy || !reason.trim()) return;
    setBusy(true); setError("");
    try {
      await api.review(run.id, { caseId: item.id, checkName: selected.name, decision, reason: reason.trim(), evidenceSha256: artifact.sha256, expectedRevision: run.revision ?? 0 });
      setReason(""); onChanged();
    } catch (e) { setError(e instanceof Error ? e.message : "提交复核失败"); }
    finally { setBusy(false); }
  }
  return <Card title="追加人工复核">
    <p className="text-xs text-ink-500">审核绑定这份案例证据，不改原始自动评分，也不会触发电商工具。已有记录只能追加更正。</p>
    {run.effectiveReview && <p className="mt-2 text-xs">复核视图 <Tag t={EVAL_LABELS[run.effectiveReview.verdict] || run.effectiveReview.verdict} c={evaluationTone(run.effectiveReview.verdict)} /> · 待处理 {run.effectiveReview.pending}</p>}
    {canReview && artifact ? <div className="mt-3 space-y-3">
      <Select aria-label="待复核断言" value={selected?.name ?? ""} disabled={busy} opts={item.checks.map(check => ({ value: check.name, label: check.name }))} onChange={e => setCheckName(e.target.value)} />
      <Select aria-label="人工复核结论" value={decision} disabled={busy} opts={[{ value: "inconclusive", label: "证据不足" }, { value: "pass", label: "通过" }, { value: "fail", label: "不通过" }]} onChange={e => setDecision(e.target.value as AgentReviewInput["decision"])} />
      <Textarea aria-label="人工复核依据" className="w-full" rows={3} value={reason} disabled={busy} onChange={e => setReason(e.target.value)} placeholder="说明结论依据，并引用已保存证据中的具体观察" />
      <p className="break-all font-mono text-[10px] text-ink-400">证据 SHA256 {artifact.sha256}</p>
      {error && <p role="alert" className="text-xs text-red-600">{error}</p>}
      <Btn disabled={!reason.trim() || busy} loading={busy} onClick={() => void submit()}>追加复核结论</Btn>
    </div> : <p className="mt-3 text-xs text-ink-500">{!artifact ? "历史原始报告仅供查看；新版本案例制品支持追加复核。" : "仅项目评审者或管理员可以提交复核。"}</p>}
    {reviews.length > 0 && <div className="mt-3 space-y-2 border-t border-line pt-3">{reviews.map(review => <div className="rounded border border-line p-2 text-xs" key={review.id}>
      <p><Tag t={EVAL_LABELS[review.decision] || review.decision} c={evaluationTone(review.decision)} /> {review.checkName}</p><p className="mt-1 whitespace-pre-wrap">{review.reason}</p><p className="mt-1 text-ink-400">r{review.revision} · {review.actorId} · {review.createdAt}</p>
    </div>)}</div>}
  </Card>;
}
