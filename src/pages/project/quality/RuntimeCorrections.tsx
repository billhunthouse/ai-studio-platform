import { useEffect, useState } from "react";
import { Btn, Field, Textarea, Tag } from "@/components/ui";
import { runtimeApi } from "@/api/runtime";
import type { RuntimeRun, RuntimeCorrection } from "@/api/types";

const pretty = (value: unknown) => JSON.stringify(value, null, 2);
const labels: Record<string, string> = { pending_review: "等待提案审核", approved: "提案已批准", rejected: "提案已驳回" };
export function RuntimeCorrections({ pid, run, canEdit, canReview, openRun }: {
  pid: string; run: RuntimeRun; canEdit: boolean; canReview: boolean; openRun: (id: string) => void;
}) {
  const design = run.steps?.find(s => s.name === "design")?.output.design as { apiCases?: unknown[] } | undefined;
  const [cases, setCases] = useState(pretty(design?.apiCases ?? []));
  const [rationale, setRationale] = useState("");
  const [basis, setBasis] = useState("");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [items, setItems] = useState<RuntimeCorrection[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  useEffect(() => {
    let active = true;
    const load = () => runtimeApi(pid).corrections(run.id).then(rows => { if (active) setItems(rows); }).catch(e => { if (active) setError(String(e)); });
    void load(); const timer = window.setInterval(() => void load(), 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [pid, run.id]);
  async function act(fn: () => Promise<unknown>, success: string) {
    setBusy(true); setError(""); setMessage("");
    try { await fn(); setItems(await runtimeApi(pid).corrections(run.id)); setMessage(success); }
    catch (e) { setError(e instanceof Error ? e.message : "修订操作失败"); }
    finally { setBusy(false); }
  }
  return <section className="space-y-3 rounded-lg border border-line p-4" aria-label="测试契约修订">
    <h3 className="font-semibold">测试契约修订与复验</h3>
    <p className="text-sm text-ink-600">适用于用例预期写错。应用源码未修改，不能据此宣布产品缺陷已修复。旧失败保留；提案批准后仍需审批新运行的冻结脚本。</p>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}
    {message && <p role="status" className="text-sm text-ink-600">{message}</p>}
    <details><summary className="cursor-pointer text-sm">提出预期契约修订</summary>
      <form className="mt-3 space-y-3" onSubmit={e => { e.preventDefault(); void act(async () => {
        const parsed: unknown = JSON.parse(cases);
        if (!Array.isArray(parsed)) throw new Error("用例必须为 JSON 数组");
        await runtimeApi(pid).proposeCorrection(run.id, { rationale, basis, apiCases: parsed });
      }, "提案已保存，等待审核修改依据与逐项差异。"); }}>
        <Field label="修订原因（至少20字）"><Textarea aria-label="修订原因" required minLength={20} className="w-full" value={rationale} onChange={e => setRationale(e.target.value)} /></Field>
        <Field label="业务依据与来源（至少20字）"><Textarea aria-label="修订依据" required minLength={20} className="w-full" value={basis} onChange={e => setBasis(e.target.value)} /></Field>
        <Field label="完整 API 用例（只修改失败用例的 HTTP 状态或预期值）"><Textarea aria-label="修订用例JSON" required rows={10} className="w-full font-mono text-xs" value={cases} onChange={e => setCases(e.target.value)} /></Field>
        <Btn disabled={!canEdit || busy} type="submit">{busy ? "正在保存…" : "提交修订提案"}</Btn>
      </form>
    </details>
    {items.map(item => <div key={item.id} className="space-y-2 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2"><Tag t={labels[item.status] ?? item.status} /><span className="break-all font-mono text-xs">{item.id}</span></div>
      <p className="whitespace-pre-wrap break-words text-sm">原因：{item.payload.rationale}</p>
      <p className="whitespace-pre-wrap break-words text-sm">依据（待人工核实）：{item.payload.basis}</p>
      {item.payload.changes.map(change => <details key={change.caseId}><summary className="cursor-pointer text-sm">{change.caseId} · 查看修改前后</summary>
        <div className="grid gap-2 md:grid-cols-2"><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all text-xs">修改前：{pretty(change.before)}</pre><pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all text-xs">修改后：{pretty(change.after)}</pre></div>
      </details>)}
      {item.status === "pending_review" && <>
        <Field label="提案审核说明"><Textarea aria-label={"提案审核说明 " + item.id} className="w-full" value={notes[item.id] ?? ""} onChange={e => setNotes({ ...notes, [item.id]: e.target.value })} /></Field>
        <div className="flex flex-wrap gap-2">{(["approved", "rejected"] as const).map(decision => <Btn key={decision} v={decision === "approved" ? "secondary" : "danger"} disabled={!canReview || busy || (notes[item.id] ?? "").trim().length < 10} onClick={() => void act(() => runtimeApi(pid).reviewCorrection(item.id, item.proposalSha256, decision, notes[item.id]), decision === "approved" ? "提案已批准，尚未执行。" : "提案已驳回，旧运行保持不变。")}>{decision === "approved" ? "批准契约修订" : "驳回契约修订"}</Btn>)}</div>
      </>}
      {item.status === "approved" && !item.rerun && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const result = await runtimeApi(pid).executeCorrection(item.id); openRun(result.id); }, "已创建新运行，等待生成脚本和再次审批。")}>应用修订并创建复验</Btn>}
      {item.rerun && <div className="flex flex-wrap items-center gap-2"><span className="text-sm">复验质量：{item.revalidationVerdict === "unverified" ? "尚未验证" : item.revalidationVerdict} · 运行状态：{item.rerun.status}</span><Btn v="ghost" onClick={() => openRun(item.rerun!.id)}>查看复验运行</Btn></div>}
    </div>)}
  </section>;
}
