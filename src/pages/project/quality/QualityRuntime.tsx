import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { RuntimeCorrections } from "./RuntimeCorrections";
import { RuntimeTrajectorySummary } from "./RuntimeTrajectorySummary";
import { RuntimeApprovalSummary } from "./RuntimeApprovalSummary";
import { RuntimeCaseBuilder } from "./RuntimeCaseBuilder";
import { runtimeApi } from "@/api/runtime";
import type { RuntimeEnvironment, RuntimeRun } from "@/api/types";
import { Btn, Card, Field, Input, Stat, Tag, Textarea } from "@/components/ui";
import { downloadBlob, downloadText } from "@/lib/download";

const labels: Record<string, string> = { queued: "排队中", running: "执行中", waiting_approval: "等待执行审批", completed: "流程完成", failed: "运行失败", cancelled: "已取消", rejected: "已驳回" };
const agents: Record<string, string> = { intake: "资料接入", requirement: "需求分析", plan: "测试规划", design: "测试设计", review: "质量评审", script: "脚本生成", approval: "人工审批", execute: "隔离执行", tools: "性能 / 安全 / 视觉", diagnose: "失败诊断", report: "质量报告", feedback: "反馈提案" };
const initial = { apiCases: [], webCases: [], capabilities: ["api"], allowWrites: false };
const pretty = (value: unknown) => JSON.stringify(value, null, 2);
const ended = new Set(["completed", "failed", "cancelled", "rejected"]);

export function QualityRuntime({ pid, canEdit, canReview }: { pid: string; canEdit: boolean; canReview: boolean }) {
  const [search, setSearch] = useSearchParams();
  const [success, setSuccess] = useState("");
  const [environments, setEnvironments] = useState<RuntimeEnvironment[]>([]);
  const [runs, setRuns] = useState<RuntimeRun[]>([]);
  const [environmentId, setEnvironmentId] = useState("");
  const [environment, setEnvironment] = useState({ name: "", apiUrl: "", webUrl: "" });
  const [requirement, setRequirement] = useState("");
  const [mode, setMode] = useState("rules");
  const [spec, setSpec] = useState(pretty(initial));
  const [detail, setDetail] = useState<RuntimeRun | null>(null);
  const selected = search.get("run") ?? "";
  const setSelected = (id: string) => { setDetail(null); setSearch({ run: id }); };
  const scope = useRef({ pid, selected });
  scope.current = { pid, selected };
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [preview, setPreview] = useState("");
  const key = useRef(crypto.randomUUID());
  const reload = useCallback(async () => {
    const api = runtimeApi(pid);
    const [envs, items, run] = await Promise.all([api.environments(), api.runs(), selected ? api.run(selected) : Promise.resolve(null)]);
    if (scope.current.pid !== pid || scope.current.selected !== selected) return;
    setEnvironments(envs); setRuns(items.filter(r => !("kind" in r.environment))); setDetail(run);
  }, [pid, selected]);
  useEffect(() => {
    let active = true;
    const tick = () => { if (active) void reload().catch(e => setError(String(e))); };
    tick(); const timer = window.setInterval(tick, 2500);
    return () => { active = false; window.clearInterval(timer); };
  }, [reload]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  async function act(fn: () => Promise<unknown>) {
    setBusy(true); setError(""); setSuccess("");
    try { await fn(); await reload(); } catch (e) { setError(e instanceof Error ? e.message : "操作失败"); }
    finally { setBusy(false); }
  }
  function editSpec(value: string) { setSpec(value); key.current = crypto.randomUUID(); }
  function addCase(value: Record<string, unknown>) {
    const current = JSON.parse(spec);
    if (!current || Array.isArray(current) || typeof current !== "object") throw new Error("高级配置应为 JSON 对象");
    if (!Array.isArray(current.apiCases)) throw new Error("apiCases 必须是数组");
    editSpec(pretty({ ...current, apiCases: [...current.apiCases, value], capabilities: Array.from(new Set([...(current.capabilities ?? []), "api"])) }));
    setSuccess("已添加用例，提交任务后才会执行。");
  }
  function example() {
    editSpec(pretty({ ...initial, apiCases: [
      { id: "products", title: "商品列表业务成功", method: "GET", path: "/api/products", status: 200, assertions: [{ path: "code", operator: "equals", expected: 0 }] },
      { id: "orders_unauthenticated", title: "未登录不能查询订单", method: "GET", path: "/api/orders", status: 401, assertions: [{ path: "code", operator: "equals", expected: 40100 }] },
    ] }));
    setRequirement("商品列表 GET /api/products 应返回 HTTP 200，业务码 code=0。\n未登录访问 GET /api/orders 应返回 HTTP 401，业务码 code=40100。");
    setMode("rules"); setSuccess("已载入 shang-pivot 只读示例，请选择正确的本地商城环境。");
  }
  async function submit() {
    const value = JSON.parse(spec);
    if (!value || Array.isArray(value) || typeof value !== "object") throw new Error("用例配置必须为 JSON 对象");
    if (mode === "rules" && (!Array.isArray(value.apiCases) || !value.apiCases.length) && (!Array.isArray(value.webCases) || !value.webCases.length)) throw new Error("请先添加用例，或选择模型设计并提供明确的接口材料");
    const run = await runtimeApi(pid).submit({ ...value, environmentId, requirement, mode }, key.current);
    setSelected(run.id); setDetail(run); key.current = crypto.randomUUID(); setSuccess("任务已入队。等待脚本审批后才会访问目标系统。");
  }
  return <div className="space-y-4">
    <Card title="Agent 测试闭环">
      <p className="text-sm text-ink-600">资料 → 规划与设计 → 脚本审批 → 独立执行 → 诊断与报告。流程完成和质量通过分别展示，所有结论可查原始证据。</p>
    </Card>
    {success && <p role="status" className="rounded border border-line p-3 text-sm">{success}</p>}
    {error && <p role="alert" className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">{error}</p>}
    <div className="grid gap-3 sm:grid-cols-3">
      <Stat label="运行记录" value={runs.length} />
      <Stat label="等待审批" value={runs.filter(r => r.status === "waiting_approval").length} />
      <Stat label="质量通过" value={runs.filter(r => r.output.verdict === "pass").length} />
    </div>
    <div className="grid items-start gap-4 xl:grid-cols-2">
      <Card title="创建测试任务">
        <form className="space-y-3" onSubmit={e => { e.preventDefault(); void act(submit); }}>
          <Field label="授权测试环境">
            <select aria-label="授权测试环境" className="w-full rounded border border-line p-2 text-sm" required value={environmentId} onChange={e => { setEnvironmentId(e.target.value); key.current = crypto.randomUUID(); }}>
              <option value="">选择环境</option>{environments.map(e => <option key={e.id} value={e.id}>{e.name} · {e.apiUrl}</option>)}
            </select>
          </Field>
          <Field label="需求与验收标准" hint="写明真实路径、业务预期和失败条件。模型不能凭空知道你的接口。">
            <Textarea required minLength={10} rows={5} className="w-full" value={requirement} onChange={e => { setRequirement(e.target.value); key.current = crypto.randomUUID(); }} />
          </Field>
          <Field label="设计方式">
            <select aria-label="设计方式" className="w-full rounded border border-line p-2 text-sm" value={mode} onChange={e => { setMode(e.target.value); key.current = crypto.randomUUID(); }}>
              <option value="rules">确定性规则 · 使用结构化用例</option><option value="model">本地真实模型 · 分析并设计用例</option>
            </select>
          </Field>
          {mode === "rules" && <RuntimeCaseBuilder onAdd={addCase} onExample={example} disabled={!canEdit || busy} />}
          <details><summary className="cursor-pointer text-sm">高级配置：用例、性能、安全与视觉</summary>
          <Field label="用例与能力配置（JSON）" hint="capabilities 支持 api / web / performance / security / visual；模型设计时可留空用例。">
            <Textarea rows={10} spellCheck={false} className="w-full font-mono text-xs" value={spec} onChange={e => editSpec(e.target.value)} />
          </Field>
          </details>
          <Btn type="submit" loading={busy} disabled={!canEdit}>提交任务</Btn>
        </form>
      </Card>
      <div className="space-y-4">
        <Card title="登记本地验收环境">
          <form className="space-y-3" onSubmit={e => { e.preventDefault(); void act(async () => { const result = await runtimeApi(pid).environment(environment); setEnvironmentId(result.id); key.current = crypto.randomUUID(); setSuccess("环境已登记并选中，可以提交测试任务。"); }); }}>
            <Field label="环境名称"><Input required className="w-full" value={environment.name} onChange={e => setEnvironment({ ...environment, name: e.target.value })} /></Field>
            <Field label="API 地址"><Input required type="url" className="w-full" placeholder="http://127.0.0.1:8086" value={environment.apiUrl} onChange={e => setEnvironment({ ...environment, apiUrl: e.target.value })} /></Field>
            <Field label="Web 地址"><Input required type="url" className="w-full" placeholder="http://127.0.0.1:5274" value={environment.webUrl} onChange={e => setEnvironment({ ...environment, webUrl: e.target.value })} /></Field>
            <Btn type="submit" v="secondary" disabled={!canEdit || busy}>登记并授权此测试环境</Btn>
          </form>
        </Card>
        <Card title="执行记录">
          <div className="max-h-96 space-y-2 overflow-auto">
            {runs.length === 0 && <p className="text-sm text-ink-500">尚未提交任务。</p>}
            {runs.map(run => <button key={run.id} onClick={() => setSelected(run.id)} className="w-full rounded-lg border border-line p-3 text-left hover:bg-ink-50">
              <div className="flex flex-wrap items-center gap-2"><Tag t={labels[run.status] ?? run.status} /><span className="text-sm">{agents[run.stage] ?? run.stage}</span><span className="text-xs">{run.output.verdict === "pass" ? "质量通过" : run.output.verdict === "block" ? "质量阻断" : "尚无质量结论"}</span></div>
              <p className="mt-1 break-all font-mono text-[11px] text-ink-500">{run.id}</p>
            </button>)}
          </div>
        </Card>
      </div>
    </div>
    {detail && <Card title="运行详情与证据">
      <div className="space-y-4">
        <p className="break-all font-mono text-xs">{detail.id} · Graph {detail.graphVersion.slice(0, 12)}</p>
        {detail.status === "queued" && <p role="status" className="text-sm text-ink-600">等待独立 Worker 领取。若持续排队，请检查 Worker 是否启动；此状态不表示执行成功。</p>}
        {detail.status === "waiting_approval" && <p role="status" className="text-sm text-ink-600">脚本已冻结，尚未执行。请展开 test_generated.py 及 execution-manifest.json 核对镜像、目标与工具版本，再填写审核说明。</p>}
        {detail.status === "waiting_approval" && <RuntimeApprovalSummary run={detail} />}
        {detail.error && <p role="alert" className="text-sm text-rose-700">{detail.error}</p>}
        <div className="flex flex-wrap gap-2">
          {!ended.has(detail.status) && <Btn v="danger" disabled={!canEdit || busy} onClick={() => void act(() => runtimeApi(pid).cancel(detail.id))}>取消运行</Btn>}
          {ended.has(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const run = await runtimeApi(pid).retry(detail.id); setSelected(run.id); })}>创建新运行复验</Btn>}
          {detail.status === "completed" && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(() => runtimeApi(pid).qualityReport(detail.id))}>登记真实质量报告</Btn>}
          {ended.has(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { await runtimeApi(pid).trajectoryAudit(detail.id); setSuccess("轨迹审计已保存，展开 trajectory-audit 制品查看逐项结果；审计通过不等于业务质量通过。"); })}>审计工具执行轨迹</Btn>}
          <Btn v="ghost" onClick={() => downloadText(detail.id + ".json", pretty(detail))}>导出运行记录</Btn>
        </div>
        {(detail.status === "waiting_approval" || detail.output.verdict === "pass") && <div className="space-y-2 rounded-lg border border-line p-3">
          <Field label="审核说明" hint="先查看下方脚本与真实证据，再记录审核结论。"><Textarea aria-label="执行审核说明" className="w-full" rows={2} minLength={3} value={note} onChange={e => setNote(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            {detail.status === "waiting_approval" ? <>
              <Btn disabled={!canReview || busy || note.trim().length < 3 || !detail.artifacts?.some(a => a.name === "execution-manifest.json")} onClick={() => void act(() => runtimeApi(pid).review(detail.id, "approved", note, detail.artifacts?.find(a => a.name === "execution-manifest.json")?.sha256 ?? ""))}>批准冻结清单执行</Btn>
              <Btn v="danger" disabled={!canReview || busy || note.trim().length < 3 || !detail.artifacts?.some(a => a.name === "execution-manifest.json")} onClick={() => void act(() => runtimeApi(pid).review(detail.id, "rejected", note, detail.artifacts?.find(a => a.name === "execution-manifest.json")?.sha256 ?? ""))}>驳回</Btn>
            </> : <Btn v="secondary" disabled={!canReview || busy || note.trim().length < 3} onClick={() => void act(() => runtimeApi(pid).baseline(detail.id, note))}>批准为视觉基线</Btn>}
          </div>
        </div>}
        <RuntimeTrajectorySummary run={detail} />
        {detail.status === "completed" && detail.output.verdict === "block" && <RuntimeCorrections key={pid + detail.id} pid={pid} run={detail} canEdit={canEdit} canReview={canReview} openRun={setSelected} />}
        <div className="grid gap-3 md:grid-cols-2">
          <div className="space-y-2">{detail.steps?.map(step => <details key={step.id} className="rounded border border-line p-3">
            <summary className="cursor-pointer text-sm">{agents[step.name] ?? step.name} · {step.mode === "model" ? "模型" : "规则/工具"} · {step.status === "completed" ? "节点完成" : step.status}</summary>
            <pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all text-xs">{pretty(step.output)}</pre>
          </details>)}</div>
          <div className="space-y-2">{detail.artifacts?.map(a => <details key={a.id} className="rounded border border-line p-3">
            <summary className="cursor-pointer break-all text-sm">{a.name}</summary>
            <p className="mt-2 break-all font-mono text-[11px] text-ink-500">SHA-256 {a.sha256}</p>
            {a.download ? <div className="mt-2 flex gap-2">
              <Btn v="ghost" onClick={() => void act(async () => downloadBlob(a.name, await runtimeApi(pid).download(a.id)))}>下载证据</Btn>
              {a.name.endsWith(".png") && <Btn v="ghost" onClick={() => void act(async () => setPreview(URL.createObjectURL(await runtimeApi(pid).download(a.id))))}>查看截图</Btn>}
            </div> : <pre className="mt-2 max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs">{pretty(a.content)}</pre>}
          </details>)}</div>
        </div>
        {preview && <img src={preview} alt="真实执行截图证据" className="max-w-full rounded border border-line" />}
        {detail.artifacts?.filter(a => a.name === "repository-lineage.json").map(a => <div key={a.id} className="rounded border border-line p-3 text-sm break-all"><p>仓库提交：{String(a.content.commit)}</p><a className="text-brand-600" href={`/project/${pid}/quality/repository?run=${a.content.designRunId}`}>查看审核用例及原始规则</a><p>{String(a.content.scopeNote)}</p></div>)}
        {detail.output.verdict && <pre className="max-h-96 overflow-auto rounded border border-line p-3 text-xs">{pretty(detail.output)}</pre>}
      </div>
    </Card>}
  </div>;
}
