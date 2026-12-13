import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";
import { automationApi } from "@/api/automation";
import type { AutomationAssetPackage, AutomationCaseSource, AutomationOracleRecord, AutomationPreparationPreview, AutomationPreparationRequest } from "@/api/types";
import { Btn, Card, Field, Input, Select, Tag, Textarea } from "@/components/ui";
import { downloadText } from "@/lib/download";
import { useApp } from "@/store/app";

const pretty = (value: unknown) => JSON.stringify(value, null, 2) ?? "缺失";
const message = (error: unknown) => error instanceof Error ? error.message : String(error);
function objectInput(text: string, label: string): Record<string, unknown> {
  const value: unknown = JSON.parse(text);
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new Error(`${label}必须为 JSON 对象`);
  return value as Record<string, unknown>;
}

export function AutomationPreparePanel({ onPrepared }: { onPrepared: () => void }) {
  const { pid } = useParams<{ pid: string }>();
  return pid ? <Preparation key={pid} pid={pid} onPrepared={onPrepared} /> : null;
}

function Preparation({ pid, onPrepared }: { pid: string; onPrepared: () => void }) {
  const { isAdmin, projectRole, projectId } = useApp();
  const canEdit = isAdmin || (projectId === pid && ["管理员", "开发者"].includes(projectRole));
  const [cases, setCases] = useState<AutomationCaseSource[]>([]);
  const [packages, setPackages] = useState<AutomationAssetPackage[]>([]);
  const [oracles, setOracles] = useState<AutomationOracleRecord[]>([]);
  const [caseId, setCaseId] = useState("");
  const [packageId, setPackageId] = useState("");
  const [oracleIds, setOracleIds] = useState<string[]>([]);
  const [testData, setTestData] = useState("{}");
  const [intent, setIntent] = useState("");
  const [credentialRef, setCredentialRef] = useState("");
  const [preview, setPreview] = useState<AutomationPreparationPreview | null>(null);
  const [previewInput, setPreviewInput] = useState("");
  const [preparedId, setPreparedId] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    let current = true;
    setLoading(true); setError(""); setPreview(null); setPreparedId("");
    const api = automationApi(pid);
    Promise.all([api.cases(), api.packages(), api.oracles()])
      .then(([items, assets, expectations]) => {
        if (current) { setCases(items); setPackages(assets); setOracles(expectations); }
      })
      .catch(e => { if (current) setError(message(e)); })
      .finally(() => { if (current) setLoading(false); });
    return () => { current = false; };
  }, [pid, revision]);
  const selected = cases.find(item => item.id === caseId);
  const selectedPackage = packages.find(item => item.id === packageId);
  const matchingOracles = oracles.filter(item => selected && (
    (item.oracle.source_type === "approved_case" && item.oracle.source_id === selected.id)
    || (item.oracle.source_type === "authorized_fixture" && item.oracle.source_id === selected.fixtureId)
  ) && item.oracle.source_version === String(selected.version));
  function changed() { setPreview(null); setPreviewInput(""); setPreparedId(""); setError(""); }
  function selectCase(id: string) {
    const item = cases.find(value => value.id === id);
    changed(); setCaseId(id); setOracleIds([]); setIntent(item?.automationIntent ? pretty(item.automationIntent) : "");
  }
  function request(): AutomationPreparationRequest {
    return { caseId, packageId, oracleIds, testData: objectInput(testData, "授权参数"),
      ...(credentialRef.trim() ? { credentialRef: credentialRef.trim() } : {}),
      ...(intent.trim() ? { intent: objectInput(intent, "资产映射") } : {}) };
  }
  async function act(action: () => Promise<void>) {
    if (busy) return;
    setBusy(true); setError("");
    try { await action(); }
    catch (e) { if (alive.current) setError(message(e)); }
    finally { if (alive.current) setBusy(false); }
  }
  async function inspect() {
    setPreview(null); setPreparedId("");
    const input = request();
    const result = await automationApi(pid).preview(input);
    if (alive.current) { setPreview(result); setPreviewInput(JSON.stringify(input)); }
  }
  async function freeze() {
    const input = request();
    if (!canEdit || preview?.status !== "READY" || JSON.stringify(input) !== previewInput) throw new Error("输入已变化，请重新预览");
    const saved = await automationApi(pid).prepare(input);
    if (alive.current) { setPreparedId(saved.id); onPrepared(); }
  }
  return <Card title="需求用例 → 资产 IR → 自动化脚本" extra={<Btn size="sm" v="ghost" disabled={loading || busy} onClick={() => setRevision(n => n + 1)}>刷新准备资料</Btn>}>
    <div className="space-y-4 text-xs">
      <p className="text-ink-500">使用已有用例和固定源码资产，逐项保留原步骤、前置条件及预期。预览不调用模型、不改写用例、不批准 Oracle、不执行测试；READY 仅表示编译就绪。</p>
      {error && <p role="alert" className="text-red-600">{error}</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="来源用例"><Select aria-label="自动化来源用例" className="w-full" value={caseId} disabled={loading || busy}
          onChange={e => selectCase(e.target.value)} opts={[{ value: "", label: loading ? "加载中…" : "请选择已有用例" }, ...cases.map(item => ({ value: item.id, label: `${item.id} · ${item.title} · ${item.status}` }))]} /></Field>
        <Field label="固定源码资产包"><Select aria-label="自动化资产包" className="w-full" value={packageId} disabled={loading || busy}
          onChange={e => { changed(); setPackageId(e.target.value); }} opts={[{ value: "", label: "请选择源码资产包" }, ...packages.map(item => ({ value: item.id, label: `${item.commit.slice(0, 12)} · ${item.assets.length} 个资产 · ${item.id.slice(0, 10)}` }))]} /></Field>
      </div>
      {selected && <div className="space-y-2 rounded border border-line p-3">
        <p>用例版本：{selected.version || "缺失"} · 审核状态：{selected.status} · 来源：{selected.sourceTrust || selected.source || "未标明"}</p>
        <p className="break-all">需求：{selected.sourceRequirementId || "未绑定批准版本"} · 版本：{selected.sourceRequirementVersionId || "缺失"} · 测试点：{selected.sourceTestPointId || "缺失"}</p>
        <p className="text-ink-500">来源标签仅供追溯，不替代需求、用例或 Oracle 审批。</p>
        <details><summary className="cursor-pointer">原步骤、预期和证据引用（只读）</summary><pre className="mt-2 max-h-60 overflow-auto whitespace-pre-wrap">{pretty({ precondition: selected.precondition, preconditions: selected.preconditions, steps: selected.steps, expected: selected.expected, assertions: selected.assertions, claimRefs: selected.sourceClaimRefs, evidenceRefs: selected.sourceEvidenceRefs })}</pre></details>
      </div>}
      {selectedPackage && <details className="rounded border border-line p-3"><summary className="cursor-pointer">源码 commit {selectedPackage.commit} · 可引用资产操作</summary>
        {selectedPackage.assets.map(asset => <p key={asset.asset_id} className="mt-2 break-all">{asset.asset_id} · {asset.verification_status} · {asset.operations.map(op => `${op.name}(${op.parameters.join(", ")})`).join("；")}</p>)}
      </details>}
      {selected && <fieldset className="space-y-2 rounded border border-line p-3" disabled={busy || loading}>
        <legend>同一来源用例/授权 fixture 版本的 Oracle</legend>
        {!matchingOracles.length && <p>没有已登记的匹配 Oracle，需由评审者补齐独立预期依据；这里不会自动创建。</p>}
        {matchingOracles.map(item => <label key={item.id} className="flex items-start gap-2 break-all">
          <input type="checkbox" aria-label={`选择 Oracle ${item.oracle.id}`} checked={oracleIds.includes(item.id)} onChange={e => { changed(); setOracleIds(values => e.target.checked ? [...values, item.id] : values.filter(id => id !== item.id)); }} />
          <span>{item.oracle.id} · {item.oracle.source_type} · 预期 {pretty(item.oracle.expected)}</span>
        </label>)}
      </fieldset>}
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="授权测试参数（JSON，不接受明文密码/令牌）"><Textarea aria-label="自动化授权参数" className="w-full font-mono" rows={4} value={testData} disabled={busy} onChange={e => { changed(); setTestData(e.target.value); }} /></Field>
        <Field label="凭据引用（可选，不是密码）"><Input aria-label="自动化凭据引用" className="w-full" value={credentialRef} disabled={busy} onChange={e => { changed(); setCredentialRef(e.target.value); }} /></Field>
      </div>
      <Field label="显式资产映射（steps / assertions / coverage；未知语义留空待补）"><Textarea aria-label="自动化资产映射" className="w-full font-mono" rows={6} value={intent} disabled={busy} onChange={e => { changed(); setIntent(e.target.value); }} /></Field>
      <div className="flex flex-wrap items-center gap-2">
        <Btn disabled={loading || busy || !caseId} onClick={() => void act(inspect)}>预览准备与缺口</Btn>
        <Btn v="secondary" disabled={!canEdit || busy || preview?.status !== "READY"} onClick={() => void act(freeze)}>冻结为准备记录</Btn>
        {!canEdit && <span className="text-ink-500">当前角色可预览，冻结需项目开发者/管理员。</span>}
      </div>
      {preview && <div className="space-y-3 rounded border border-line p-3">
        <Tag t={preview.status === "READY" ? "READY · 编译就绪，尚未执行" : "NEEDS_REVIEW · 需补齐依据"} c={preview.status === "READY" ? "blue" : "amber"} />
        <p>本次预览模型调用 {preview.usage.calls} · Token {preview.usage.inputTokens + preview.usage.outputTokens}</p>
        {preview.gaps.map((gap, i) => <p key={`${gap.code}-${i}`} role="alert">{gap.field}：{gap.message}</p>)}
        {preview.ir && <details><summary className="cursor-pointer">冻结 IR 预览 · {preview.irHash}</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap">{pretty(preview.ir)}</pre></details>}
        {preview.script && <details><summary className="cursor-pointer">确定性 Python 脚本预览 · {preview.scriptHash}</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap">{preview.script}</pre></details>}
      </div>}
      {preparedId && <div className="space-y-2 rounded border border-line p-3">
        <p className="break-all">已冻结：{preparedId}。尚未提交 Runtime 或批准执行。</p>
        <Btn v="ghost" disabled={busy} onClick={() => void act(async () => { const value = await automationApi(pid).script(preparedId); if (alive.current) downloadText(`${value.caseId}.py`, value.source, "text/x-python;charset=utf-8"); })}>下载已校验脚本</Btn>
      </div>}
    </div>
  </Card>;
}
