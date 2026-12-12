import { useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import type { QualityEvidence, QualityReview, QualityRun } from "@/api/types";
import { DetailDrawer } from "@/components/business";
import { Btn, Card, Field, Table, Textarea } from "@/components/ui";
import { downloadText } from "@/lib/download";
import { Code, date, errorClass, errorText, json, ResultTag, ReviewTag, selectClass, type QualityProps } from "./shared";

export function QualityRuns({ pid, api, workspace, catalog, refresh }: QualityProps) {
  const [params, setParams] = useSearchParams();
  const runId = params.get("run");
  const [run, setRun] = useState<QualityRun>();
  const [evidenceId, setEvidenceId] = useState("");
  const [evidence, setEvidence] = useState<QualityEvidence>();
  const [runError, setRunError] = useState("");
  const [evidenceError, setEvidenceError] = useState("");
  useEffect(() => {
    if (!runId) return;
    let active = true;
    setRun(undefined);
    setRunError("");
    api.run(runId).then(value => { if (active) setRun(value); })
      .catch(cause => { if (active) setRunError(errorText(cause)); });
    return () => { active = false; };
  }, [pid, runId]);

  useEffect(() => {
    if (!evidenceId) return;
    let active = true;
    setEvidence(undefined);
    setEvidenceError("");
    api.evidence(evidenceId).then(value => { if (active) setEvidence(value); })
      .catch(cause => { if (active) setEvidenceError(errorText(cause)); });
    return () => { active = false; };
  }, [pid, evidenceId]);

  function pick(id?: string) {
    setEvidenceId("");
    setParams(id ? { run: id } : {});
  }

  const skillName = (id: string) => catalog.skills.find(item => item.id === id)?.title ?? id;
  const active = run?.id === runId ? run : undefined;

  return <>
    <Card title="质量任务">
      {workspace.runs.length ? <Table cols={["任务", "检测结果", "人工审批", "发起人", "时间"]} rows={workspace.runs.map(item => [
        skillName(item.skill), <ResultTag status={item.status} />, <ReviewTag status={item.review} />,
        item.createdBy, date(item.createdAt),
      ])} actions={index => <Btn v="ghost" size="sm" onClick={() => pick(workspace.runs[index].id)}>查看结果</Btn>} />
        : <p className="text-sm text-ink-500">暂无任务。运行 Skill 后，结果和审批记录会出现在这里。</p>}
    </Card>
    <DetailDrawer open={!!runId} title={active ? skillName(active.skill) : "任务结果"} onClose={() => pick()} fields={active ? [
      { label: "任务", value: active.id }, { label: "版本", value: active.version },
      { label: "检测结果", value: <ResultTag status={active.result.status} /> },
      { label: "人工审批", value: <ReviewTag status={active.review} /> },
    ] : []}>
      {runError && <p role="alert" className={errorClass}>{runError}</p>}
      {!runError && !active && <p role="status" className="text-sm">正在加载任务结果…</p>}
      {active && <div className="space-y-4">
        <p className="text-sm text-ink-800">{active.result.summary}</p>
        {active.result.findings.length > 0 && <section className="space-y-2">
          <h4 className="text-sm font-semibold">检查发现</h4>
          {active.result.findings.map((item, i) => <article key={i} className="space-y-1 rounded-lg border border-line p-3 text-xs">
            <p className="font-semibold">{item.rule}{item.severity === "critical" ? " · 关键" : ""}</p>
            <p className="break-all text-ink-700">{item.evidence}</p>
            <p className="break-all text-ink-500">{item.action}</p>
          </article>)}
        </section>}
        {active.result.advisory && <section className="space-y-2">
          <h4 className="text-sm font-semibold">本地模型建议 · {active.result.advisory.model}</h4>
          {active.result.advisory.findings.map((item, i) => <article className="rounded-lg border border-line p-3 text-xs" key={i}>
            <p className="font-medium">{item.question}</p><p className="mt-1 text-ink-600">原文：{item.quote}</p>
          </article>)}
          {active.result.advisory.findings.length === 0 && <p className="text-xs text-ink-500">没有带有效原文引用的建议。</p>}
          {active.result.advisory.excluded > 0 && <p className="text-xs text-ink-500">已过滤 {active.result.advisory.excluded} 条无有效引用的建议。</p>}
        </section>}
        {active.result.artifacts.map((item, i) => <details key={i} className="space-y-2 rounded-lg border border-line p-3 text-sm">
          <summary className="cursor-pointer font-medium">{item.name}</summary>
          <Code value={item.content} />
          <Btn size="sm" v="secondary" onClick={() => downloadText(item.name,
            typeof item.content === "string" ? item.content : json(item.content), item.media_type)}>下载制品</Btn>
        </details>)}
        <details className="space-y-2 rounded-lg border border-line p-3 text-sm">
          <summary className="cursor-pointer font-medium">任务输入与关联</summary>
          <Code value={active.input} />
          <div className="flex flex-wrap gap-2">
            {active.evidenceIds.map(id => <Btn key={id} size="sm" v="secondary" onClick={() => setEvidenceId(id)}>
              {workspace.evidence.find(item => item.id === id)?.title ?? id}
            </Btn>)}
            {active.upstreamIds.map(id => <Btn key={id} size="sm" v="secondary" onClick={() => pick(id)}>
              上游任务 · {skillName(workspace.runs.find(item => item.id === id)?.skill ?? id)}
            </Btn>)}
          </div>
          {evidenceId && <div className="space-y-2 border-t border-line pt-2">
            {evidenceError && <p className={errorClass} role="alert">{evidenceError}</p>}
            {!evidenceError && evidence?.id !== evidenceId && <p role="status">正在加载证据…</p>}
            {evidence?.id === evidenceId && <><p className="text-xs font-medium">{evidence.title}</p><Code value={evidence.body} /></>}
          </div>}
        </details>
        {active.review === "pending" && workspace.canReview && <RunApproval key={active.id} save={async (decision, note) => {
          const updated = await api.review(active.id, decision, note);
          setRun(updated);
          void refresh().catch(() => undefined);
        }} />}
        {active.review !== "pending" && <section className="space-y-2 border-t border-line pt-3 text-xs">
          <p className="font-medium">{active.reviewer} · {active.reviewedAt ? date(active.reviewedAt) : ""}</p>
          <p className="whitespace-pre-wrap break-all">{active.reviewNote}</p>
        </section>}
        <Link className="inline-block text-xs text-brand-600" to={"/project/" + pid + "/quality?skill=" + encodeURIComponent(active.skill)}>用此 Skill 新建任务</Link>
      </div>}
    </DetailDrawer>
  </>;
}

function RunApproval({ save }: { save: (decision: Exclude<QualityReview, "pending">, note: string) => Promise<void> }) {
  const [decision, setDecision] = useState<Exclude<QualityReview, "pending">>("approved");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await save(decision, note);
    } catch (cause) {
      setError(errorText(cause));
    } finally {
      setBusy(false);
    }
  }
  return <form onSubmit={submit} className="space-y-3 border-t border-line pt-4">
    <h4 className="text-sm font-semibold">人工审批</h4>
    <Field label="审批结论">
      <select className={selectClass} value={decision} onChange={event => setDecision(event.target.value as typeof decision)}>
        <option value="approved">通过</option><option value="rejected">退回</option>
      </select>
    </Field>
    <Field label="审核意见"><Textarea className="w-full" required maxLength={2000} rows={3} value={note}
      onChange={event => setNote(event.target.value)} /></Field>
    {error && <p className={errorClass} role="alert">{error}</p>}
    <Btn type="submit" loading={busy}>提交审批</Btn>
  </form>;
}
