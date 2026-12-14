import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { downloadText } from "@/lib/download";
import { runtimeApi } from "@/api/runtime";
import type { CapabilityRun } from "@/api/types";
import { Btn, Card, Field, Select, Tag, Textarea } from "@/components/ui";

const terminal = new Set(["completed", "failed", "cancelled", "rejected"]);
const labels: Record<string, string> = { queued: "排队等待 Worker", running: "模型处理中", completed: "产物已生成", failed: "运行失败", cancelled: "已取消" };
const pretty = (value: unknown) => JSON.stringify(value, null, 2);

export function QualityCapabilities({ pid, canEdit, canReview }: { pid: string; canEdit: boolean; canReview: boolean }) {
  const [params, setParams] = useSearchParams();
  const selected = params.get("run") ?? "";
  const [runs, setRuns] = useState<CapabilityRun[]>([]);
  const [detail, setDetail] = useState<CapabilityRun | null>(null);
  const [requirement, setRequirement] = useState("");
  const [upstream, setUpstream] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const key = useRef(crypto.randomUUID());
  const designKey = useRef(crypto.randomUUID());
  const current = useRef(selected); current.current = selected;
  const reload = useCallback(async () => {
    const api = runtimeApi(pid);
    const [list, value] = await Promise.all([api.capabilityRuns(), selected ? api.capabilityRun(selected) : Promise.resolve(null)]);
    if (current.current !== selected) return;
    setRuns(list); setDetail(value);
  }, [pid, selected]);
  useEffect(() => {
    let live = true;
    const tick = () => { if (live) void reload().catch(e => { if (live) setError(String(e)); }); };
    tick(); const timer = window.setInterval(tick, 2500);
    return () => { live = false; window.clearInterval(timer); };
  }, [reload]);
  useEffect(() => { setNote(""); setDetail(null); }, [selected]);
  async function act(action: () => Promise<void>) {
    setBusy(true); setError(""); setMessage("");
    try { await action(); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  }
  function open(id: string) { setParams({ run: id }); }
  const approved = runs.filter(r => r.output.capability === "requirement" && r.status === "completed" && r.approval.decision === "approved");
  const artifact = detail?.artifacts?.find(a => a.name === "capability-result.json");
  return <div className="space-y-4">
    <Card title="独立 Agent 能力">
      <p className="text-sm text-ink-600">单独分析需求，再选择审核过的分析版本生成用例。使用真实模型及独立 Worker，不需要测试环境；生成产物须经审核，尚未执行任何业务测试。</p>
    </Card>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {message && <p role="status" className="text-sm text-ink-700">{message}</p>}
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Card title="独立需求分析">
        <form className="space-y-3" onSubmit={e => { e.preventDefault(); void act(async () => {
          const run = await runtimeApi(pid).submitCapability({ capability: "requirement", requirement, idempotencyKey: key.current });
          key.current = crypto.randomUUID(); open(run.id); setMessage("需求分析已入队；完成后请核对规则、风险和待确认项。");
        }); }}>
          <Field label="需求材料" hint="提供业务描述、真实接口契约或技术要求；材料不足会留下待确认项，不代表业务事实已经验证。">
            <Textarea aria-label="需求材料" required minLength={10} maxLength={20000} rows={7} className="w-full" value={requirement} onChange={e => { setRequirement(e.target.value); key.current = crypto.randomUUID(); }} />
          </Field>
          <Btn type="submit" loading={busy} disabled={!canEdit}>仅分析需求</Btn>
        </form>
      </Card>
      <Card title="基于已审核分析生成用例">
        <form className="space-y-3" onSubmit={e => { e.preventDefault(); void act(async () => {
          const run = await runtimeApi(pid).submitCapability({ capability: "design", upstreamRunId: upstream, idempotencyKey: designKey.current });
          designKey.current = crypto.randomUUID(); open(run.id); setMessage("用例设计已入队，绑定上游产物哈希；不会重新调用需求分析。");
        }); }}>
          <Field label="上游需求分析版本">
            <Select aria-label="上游需求分析版本" className="w-full" required value={upstream} onChange={e => { setUpstream(e.target.value); designKey.current = crypto.randomUUID(); }} opts={[
              { label: "选择已审核分析", value: "" }, ...approved.map(r => ({ label: `${r.output.result?.summary?.slice(0, 40) ?? "需求分析"} · ${r.id.slice(-8)}`, value: r.id })),
            ]} />
          </Field>
          {!approved.length && <p className="text-sm text-ink-500">尚无审核通过的分析。请先运行并审核左侧产物。</p>}
          <p className="text-sm text-ink-600">输出 API / Web 结构化用例草稿。用例审核不等于脚本执行审批，当前页面不会访问目标系统。</p>
          <Btn type="submit" loading={busy} disabled={!canEdit || !upstream}>仅生成用例</Btn>
        </form>
      </Card>
    </div>
    <Card title="独立能力运行记录">
      {!runs.length && <p className="text-sm text-ink-500">尚无运行记录。</p>}
      <div className="max-h-80 space-y-2 overflow-auto">{runs.map(run => <button key={run.id} className="w-full rounded border border-line p-3 text-left hover:bg-ink-50" onClick={() => open(run.id)}>
        <div className="flex flex-wrap gap-2"><Tag t={labels[run.status] ?? run.status} />
          <span className="text-sm">{run.output.capability === "design" ? "用例设计" : run.output.capability === "requirement" ? "需求分析" : run.environment.name}</span>
          {!!run.approval.decision && <Tag t={run.approval.decision === "approved" ? "产物审核通过" : "产物已驳回"} />}
        </div><p className="mt-1 break-all font-mono text-xs">{run.id}</p>
      </button>)}</div>
    </Card>
    {detail && <Card title="产物、来源与审核">
      <div className="space-y-4">
        <p className="break-all font-mono text-xs">{detail.id} · Graph {detail.graphVersion.slice(0, 12)}</p>
        <p role="status" className="text-sm">{labels[detail.status] ?? detail.status}。产物审核与业务测试通过是不同结论。</p>
        {detail.error && <p role="alert" className="text-sm text-rose-700">{detail.error}</p>}
        {!terminal.has(detail.status) && <Btn v="danger" disabled={!canEdit || busy} onClick={() => void act(async () => { await runtimeApi(pid).cancel(detail.id); setMessage("已请求取消。"); })}>取消任务</Btn>}
        {terminal.has(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const r = await runtimeApi(pid).retry(detail.id); open(r.id); setMessage("已创建新运行；原结果保留，新产物需要重新审核。"); })}>创建新版本运行</Btn>}
        {detail.output.upstream && <p className="break-all text-sm">来源版本：<Link className="text-brand-600" to={`?run=${detail.output.upstream.runId}`}>{detail.output.upstream.runId}</Link><br />SHA256 {detail.output.upstream.artifactSha256}</p>}
        {detail.output.result && <Btn v="ghost" onClick={() => downloadText(detail.id + "-产物.json", pretty(detail))}>导出产物与来源</Btn>}
        {detail.output.result && <div className="space-y-3">
          {detail.output.result.summary && <p className="text-sm">{detail.output.result.summary}</p>}
          {([['业务规则', detail.output.result.rules], ['风险', detail.output.result.risks], ['待确认项', detail.output.result.questions]] as const).map(([label, values]) => values && <div key={label}>
            <h3 className="text-sm font-medium">{label}</h3><ul className="list-disc space-y-1 pl-5 text-sm">{values.length ? values.map((value, i) => <li key={i}>{value}</li>) : <li>模型未列出，仍需人工核对</li>}</ul>
          </div>)}
          {detail.output.result.rationale && <p className="text-sm">设计说明：{detail.output.result.rationale}</p>}
          {detail.output.result.apiCases && <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded border border-line p-3 text-xs">{pretty({ apiCases: detail.output.result.apiCases, webCases: detail.output.result.webCases })}</pre>}
        </div>}
        {!!detail.output.validationIssues?.length && <p role="alert" className="text-sm text-rose-700">不可批准：{detail.output.validationIssues.join("；")}</p>}
        {detail.status === "completed" && artifact && !detail.approval.decision && <div className="space-y-2">
          <p className="break-all font-mono text-xs">审核绑定 SHA256 {artifact.sha256}</p>
          <Field label="产物审核说明"><Textarea aria-label="产物审核说明" rows={3} className="w-full" minLength={3} value={note} onChange={e => setNote(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">{([['approved', '批准此产物版本'], ['rejected', '驳回此产物']] as const).map(([decision, label]) => <Btn key={decision} v={decision === 'approved' ? 'primary' : 'danger'} disabled={!canReview || busy || note.trim().length < 3 || (decision === 'approved' && !!detail.output.validationIssues?.length)} onClick={() => void act(async () => {
            await runtimeApi(pid).reviewCapability(detail.id, artifact.sha256, decision, note); setMessage("审核决定已保存；管理员自审会记录为显式例外。");
          })}>{label}</Btn>)}</div>
        </div>}
        {!!detail.approval.decision && <p className="text-sm">审核：{detail.approval.decision === "approved" ? "通过" : "驳回"} · {detail.approval.mode === "admin-self-override" ? "管理员自审例外已留痕" : "独立审核"}</p>}
        <details><summary className="cursor-pointer text-sm">查看输入来源、模型调用与原始产物</summary><pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs">{pretty({ sources: detail.output.evidence, modelCalls: detail.output.modelCalls, artifacts: detail.artifacts, events: detail.events })}</pre></details>
      </div>
    </Card>}
  </div>;
}
