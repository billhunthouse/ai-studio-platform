import { useEffect, useRef, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { automationApi, type AutomationPrepared, type AutomationRun } from "@/api/automation";
import { runtimeApi } from "@/api/runtime";
import type { RuntimeEnvironment } from "@/api/types";
import { Btn, Card, Field, Select, Tag, Textarea } from "@/components/ui";
import { downloadBlob, downloadText } from "@/lib/download";
import { useApp } from "@/store/app";
import { automationStatus, automationUsage, automationVerdict, isAutomationTerminal } from "./automationStatus";
import { AllureReportPanel } from "./AllureReportPanel";

const pretty = (value: unknown) => JSON.stringify(value, null, 2) ?? "缺失";
const message = (error: unknown) => error instanceof Error ? error.message : String(error);
const stages: Record<string, string> = { automation_prepare: "冻结资产与脚本", approval: "人工审批", automation_execute: "隔离执行", automation_report: "独立判定", rejected: "审批驳回" };
function Json({ title, value }: { title: string; value: unknown }) {
  return <details className="rounded border border-line p-3"><summary className="cursor-pointer text-xs">{title}</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-all text-xs">{pretty(value)}</pre></details>;
}

export function AutomationPanel() {
  const { pid } = useParams<{ pid: string }>();
  const [search] = useSearchParams();
  const requestedRun = search.get("automationRun") ?? "";
  return pid ? <ProjectAutomation key={`${pid}:${requestedRun}`} pid={pid} requestedRun={requestedRun} /> : <Card title="资产驱动自动化"><Tag t="项目上下文缺失，无法加载" c="amber" /></Card>;
}

function ProjectAutomation({ pid, requestedRun }: { pid: string; requestedRun: string }) {
  const [, setSearch] = useSearchParams();
  const { toast, isAdmin, projectRole, projectId, setDockOpen } = useApp();
  const canEdit = isAdmin || (projectId === pid && ["管理员", "开发者"].includes(projectRole));
  const canReview = isAdmin || (projectId === pid && ["管理员", "评审者"].includes(projectRole));
  const [prepared, setPrepared] = useState<AutomationPrepared[]>([]);
  const [environments, setEnvironments] = useState<RuntimeEnvironment[]>([]);
  const [runs, setRuns] = useState<AutomationRun[]>([]);
  const [preparedId, setPreparedId] = useState("");
  const [environmentId, setEnvironmentId] = useState("");
  const [run, setRun] = useState<AutomationRun | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [listError, setListError] = useState("");
  const [pollError, setPollError] = useState("");
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [note, setNote] = useState("");
  const [checkedHash, setCheckedHash] = useState("");
  const alive = useRef(true), acting = useRef(false), pollEpoch = useRef(0);
  const submitKey = useRef({ input: "", key: "" });
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    let active = true;
    setLoading(true); setListError("");
    Promise.all([automationApi(pid).prepared(), runtimeApi(pid).environments(), automationApi(pid).runs()])
      .then(([items, envs, history]) => { if (active) { setPrepared(items); setEnvironments(envs); setRuns(history); } })
      .catch(e => { if (active) setListError(message(e)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [pid, refresh]);

  const runId = requestedRun || run?.id, runStatus = run?.status;
  useEffect(() => {
    if (!runId) return;
    let active = true, timer: number | undefined;
    async function tick() {
      const epoch = pollEpoch.current;
      try {
        const next = await runtimeApi(pid).run(runId!);
        if (!active) return;
        if (epoch === pollEpoch.current) {
          setRun(next); setPollError("");
          if (isAutomationTerminal(next.status)) return;
        }
      } catch (e) { if (active && epoch === pollEpoch.current) setPollError(`轮询失败：${message(e)}；当前显示为最后快照，稍后重试。`); }
      if (active) timer = window.setTimeout(() => void tick(), 2500);
    }
    void tick();
    return () => { active = false; window.clearTimeout(timer); };
  }, [pid, runId, runStatus, refresh]);

  const selected = prepared.find(item => item.id === preparedId);
  const environment = environments.find(item => item.id === environmentId);
  const manifest = run?.artifacts?.find(a => a.name === "execution-manifest.json");
  const status = run ? automationStatus(run) : null;
  const report = run?.output;
  const activeRun = !!runId && (!run || !isAutomationTerminal(run.status));
  async function act(action: () => Promise<void>) {
    if (acting.current) return;
    acting.current = true; setBusy(true); setError("");
    try { await action(); }
    catch (e) { if (alive.current) { setError(message(e)); toast(message(e)); } }
    finally { acting.current = false; if (alive.current) setBusy(false); }
  }
  async function submit() {
    if (!selected || !environment || !canEdit || activeRun) return;
    const input = JSON.stringify([pid, selected.id, environment.id]);
    if (submitKey.current.input !== input) submitKey.current = { input, key: crypto.randomUUID() };
    const next = await automationApi(pid).submit(selected.id, environment.id, submitKey.current.key);
    if (!alive.current) return;
    submitKey.current = { input: "", key: "" }; pollEpoch.current++;
    setRun(next); setNote(""); setCheckedHash(""); setPollError(""); setDockOpen(true);
    setSearch(current => { const nextSearch = new URLSearchParams(current); nextSearch.set("automationRun", next.id); return nextSearch; });
    toast("已提交冻结记录，等待人工审批；尚不代表执行或通过。");
  }
  async function review(decision: "approved" | "rejected") {
    if (!run || run.status !== "waiting_approval" || !manifest?.sha256 || !canReview || note.trim().length < 3) return;
    if (decision === "approved" && checkedHash !== manifest.sha256) return;
    pollEpoch.current++;
    const next = await runtimeApi(pid).review(run.id, decision, note.trim(), manifest.sha256);
    if (!alive.current) return;
    pollEpoch.current++; setRun({ ...next, artifacts: run.artifacts }); setCheckedHash("");
    toast(decision === "approved" ? "已批准当前冻结清单，等待执行结果。" : "已驳回当前冻结清单。");
  }

  return <Card title="资产驱动自动化" extra={<Btn v="ghost" size="sm" disabled={loading || busy} onClick={() => setRefresh(n => n + 1)}>刷新记录</Btn>}>
    <div className="space-y-4 text-xs">
      <p className="text-ink-500">选择已冻结用例与授权环境 → 提交 → 人工审批 → 隔离执行 → 独立判定。流程 completed 不等于测试 PASS。</p>
      {listError && <p role="alert"><Tag t="加载失败" c="red" /> {listError}（已有列表不可用于提交，请刷新）</p>}
      {error && <p role="alert"><Tag t="操作失败" c="red" /> {error}</p>}
      {pollError && <p role="alert"><Tag t="状态可能过期" c="amber" /> {pollError}</p>}
      {requestedRun && !run && !pollError && <p role="status">正在恢复运行 {requestedRun}…</p>}
      <div className="grid gap-3 md:grid-cols-3">
        <Field label="冻结记录（prepared）"><Select className="w-full" aria-label="冻结记录" value={preparedId} disabled={loading || busy || activeRun}
          onChange={e => setPreparedId(e.target.value)} opts={[{ value: "", label: loading ? "加载中…" : "请选择冻结记录" }, ...prepared.map(item => ({ value: item.id, label: `${item.caseId} · ${item.id.slice(0, 12)}` }))]} /></Field>
        <Field label="Runtime 授权环境"><Select className="w-full" aria-label="自动化执行环境" value={environmentId} disabled={loading || busy || activeRun}
          onChange={e => setEnvironmentId(e.target.value)} opts={[{ value: "", label: "请选择已登记环境" }, ...environments.map(item => ({ value: item.id, label: `${item.name} · ${item.apiUrl}` }))]} /></Field>
        <Field label="历史运行（报告 / 断言 / 证据）"><Select className="w-full" aria-label="历史自动化运行" value={requestedRun} disabled={loading || busy}
          onChange={e => { const id = e.target.value; if (id) setSearch(current => { const next = new URLSearchParams(current); next.set("automationRun", id); return next; }); }}
          opts={[{ value: "", label: runs.length ? "请选择已完成或进行中的运行" : "暂无自动化运行" }, ...runs.map(item => ({ value: item.id, label: `${item.id} · ${item.output?.finalStatus ?? item.status}` }))]} /></Field>
      </div>
      {!loading && !listError && !prepared.length && <p>暂无冻结记录。需先通过自动化准备接口冻结已审核用例、资产与 Oracle；此入口不生成占位脚本。</p>}
      {!loading && !listError && !environments.length && <p>暂无 Runtime 环境，请先在现有质量运行台登记授权环境。</p>}
      {selected && <div className="space-y-2 rounded border border-line p-3">
        <p className="break-all">用例：{selected.caseId} · 版本：{selected.ir?.case_version || "缺失"} · 源码：{selected.ir?.source_commit || "缺失"}</p>
        <p className="break-all">资产包 packageId：{selected.packageId || "缺失"}</p>
        <p className="break-all font-mono">IR SHA-256：{selected.irHash || "缺失"}<br />脚本 SHA-256：{selected.scriptHash || "缺失"}</p>
        <p>{automationUsage(selected.usage)} · 开发助手 Token：未知（宿主未提供）</p>
        <p className="break-all">资产版本：{selected.ir?.asset_references?.map(a => `${a.asset_id}@${a.version}`).join("；") || "缺失"}</p>
        <p className="break-all">Oracle 引用：{selected.ir?.oracle_references?.join("；") || "缺失"}</p>
        {selected.oracles?.length ? selected.oracles.map(o => <p key={o.id} className="break-all">{o.id} → {o.source_type} / {o.source_id}@{o.source_version} / SHA-256 {o.source_hash}</p>) : <Tag t="Oracle 来源详情缺失" c="amber" />}
        <Json title="冻结 IR 与 usage（只读）" value={{ ir: selected.ir ?? null, usage: selected.usage ?? null }} />
      </div>}
      {environment && <p className="break-all">选中环境：{environment.name} · API {environment.apiUrl || "缺失"} · Web {environment.webUrl || "缺失"}</p>}
      <div className="flex flex-wrap items-center gap-2">
        <Btn disabled={!canEdit || loading || !!listError || busy || !selected || !environment || activeRun} onClick={() => void act(submit)}>提交冻结记录运行</Btn>
        {!canEdit && <span className="text-ink-500">当前角色仅可查看或审核，提交需项目开发者/管理员权限。</span>}
        {activeRun && <span className="text-ink-500">当前运行尚未结束；请先完成审批或等待结果。</span>}
      </div>
      {run && status && <div className="space-y-3 border-t border-line pt-4">
        <div className="flex flex-wrap items-center gap-2" role="status"><span>流程</span><Tag t={status.lifecycle.label} c={status.lifecycle.tone} /><span>独立 finalStatus</span><Tag t={status.verdict.label} c={status.verdict.tone} /></div>
        <p className="break-all">运行 {run.id} · 当前阶段：{stages[run.stage] || run.stage || "缺失"}</p>
        <p className="break-all">冻结运行环境：{run.environment?.name || "缺失"} · API {run.environment?.apiUrl || "缺失"} · Web {run.environment?.webUrl || "缺失"}</p>
        {run.status === "queued" && <p>等待独立 Worker 领取；持续排队请检查 Worker，不能视为成功。</p>}
        {run.error && <p role="alert"><Tag t="运行错误" c="red" /> {run.error}</p>}
        {manifest ? <><p className="break-all font-mono">审批 manifest SHA-256：{manifest.sha256 || "缺失"}</p><Json title="审批清单：核对脚本、资产、Oracle、环境与镜像" value={manifest.content} /></> : <Tag t="审批 manifest 尚未生成或缺失" c="amber" />}
        {run.status === "waiting_approval" && <div className="space-y-2 rounded border border-line p-3">
          <p>尚未执行。请查看清单及下方脚本制品，明确确认后才能执行；此入口不会自动审批。</p>
          <label className="flex items-center gap-2"><input type="checkbox" disabled={!canReview || busy || !manifest?.sha256} checked={!!manifest?.sha256 && checkedHash === manifest.sha256} onChange={e => setCheckedHash(e.target.checked ? manifest?.sha256 ?? "" : "")} />已核对当前哈希对应的清单与脚本，授权在上述环境执行</label>
          <Field label="审核说明（至少 3 字）"><Textarea aria-label="自动化审核说明" className="w-full" rows={2} value={note} disabled={!canReview || busy} onChange={e => setNote(e.target.value)} /></Field>
          <div className="flex flex-wrap gap-2">
            <Btn disabled={!canReview || busy || note.trim().length < 3 || !manifest?.sha256 || checkedHash !== manifest.sha256} onClick={() => void act(() => review("approved"))}>批准此清单执行</Btn>
            <Btn v="danger" disabled={!canReview || busy || note.trim().length < 3 || !manifest?.sha256} onClick={() => void act(() => review("rejected"))}>驳回</Btn>
          </div>
          {!canReview && <p>当前角色无审批权限，请由项目评审者或管理员操作。</p>}
        </div>}
        {run.approval && Object.keys(run.approval).length > 0 && <Json title="已记录的审批决定" value={run.approval} />}
        <AllureReportPanel key={run.id} pid={pid} runId={run.id} completed={run.status === "completed"} canGenerate={canEdit} />
        <p>{automationUsage(report?.usage)}（独立报告口径）</p>
        {[...(report?.integrityIssues ?? []), ...(report?.executionIssues ?? [])].map((issue, i) => <p key={i} role="alert"><Tag t="报告问题" c="amber" /> {issue}</p>)}
        <div className="space-y-2"><p className="font-medium">逐断言结果</p>
          {!report?.assertionResults?.length && <Tag t="断言结果尚未生成或缺失，不能视为通过" c="amber" />}
          {report?.assertionResults?.map((row, i) => {
            const verdict = automationVerdict(row.status);
            return <div key={`${row.id}-${i}`} className="space-y-1 rounded border border-line p-3">
              <div className="flex flex-wrap gap-2"><span>{row.id || "断言 ID 缺失"} · {row.required === true ? "必要断言" : row.required === false ? "可选断言" : "必要性未知"}</span><Tag t={verdict.label} c={verdict.tone === "green" && report.finalStatus !== "PASS" ? "gray" : verdict.tone} /></div>
              <p className="break-all">Oracle：{row.oracleId || "缺失"} · 期望：{pretty(row.expected)} · 实际：{pretty(row.actual)}</p>
              <p className="break-all">证据：{row.source?.file || "缺失"} · SHA-256：{row.source?.sha256 || "缺失"}</p>
              {row.error && <p role="alert">{row.error}</p>}
            </div>;
          })}
        </div>
        <div className="space-y-2"><p className="font-medium">制品与证据</p>
          {!run.artifacts?.some(a => a.kind === "executor-evidence") && <Tag t="执行证据尚未生成或缺失" c="amber" />}
          {run.artifacts?.map(a => <details key={a.id} className="rounded border border-line p-3">
            <summary className="cursor-pointer break-all">{a.name} · {a.kind}</summary>
            <p className="my-2 break-all font-mono">SHA-256：{a.sha256 || "缺失"}</p>
            {!a.download && <pre className="mb-2 max-h-80 overflow-auto whitespace-pre-wrap break-all">{pretty(a.content)}</pre>}
            <Btn v="ghost" size="sm" disabled={busy} onClick={() => void act(async () => {
              if (a.download) { const blob = await runtimeApi(pid).download(a.id); if (alive.current) downloadBlob(a.name, blob); }
              else downloadText(a.name, pretty(a.content), "application/json;charset=utf-8");
            })}>下载{a.download ? "证据" : "制品 JSON"}</Btn>
          </details>)}
        </div>
        <Json title="独立报告原文（包含资产版本、哈希与用量）" value={report} />
      </div>}
    </div>
  </Card>;
}
