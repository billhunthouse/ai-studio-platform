import { useMemo, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { agentEvalApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { AgentEvalVerify, AgentRealCall, AgentRunPanel } from "@/components/business";
import { AgentTargetPanel } from "@/components/business/AgentTargetPanel";
import { Btn, Card, Tag } from "@/components/ui";

const TABS = [{ key: "verify", label: "独立测评" }, { key: "chat", label: "电商真实对话" }, { key: "runs", label: "报告与执行证据" }];
export function AgentEval() {
  const { pid = "" } = useParams<{ pid: string }>();
  return <AgentEvalWorkspace key={pid} pid={pid} />;
}
function AgentEvalWorkspace({ pid }: { pid: string }) {
  const api = useMemo(() => agentEvalApi(pid), [pid]);
  const { isAdmin, projectId, projectRole } = useApp();
  const member = projectId === pid;
  const canRun = isAdmin || member && ["管理员", "开发者"].includes(projectRole);
  const canManage = isAdmin || member && projectRole === "管理员";
  const canReview = isAdmin || member && ["管理员", "评审者"].includes(projectRole);
  const [params, setParams] = useSearchParams();
  const [revision, setRevision] = useState(0);
  const tab = TABS.some(item => item.key === params.get("tab")) ? params.get("tab")! : "verify";
  const targets = useAsync(() => api.targets(), [api, revision], null);
  const target = targets.data?.items.find(item => item.id === params.get("target")) ?? targets.data?.items[0];
  const health = useAsync(() => target ? api.health(target.id) : Promise.resolve(null), [api, target?.id, target?.revision, revision], null);
  const datasets = useAsync(() => api.datasets(), [api, revision], null);
  const update = (values: Record<string, string>) => setParams(current => {
    const next = new URLSearchParams(current);
    for (const [key, value] of Object.entries(values)) value ? next.set(key, value) : next.delete(key);
    return next;
  }, { replace: true });
  const currentHealth = !health.loading && !health.error && health.data && health.data.targetId === target?.id ? health.data.health : null;
  return <div className="space-y-5">
    <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-4">
      <div><h2 className="text-xl font-semibold">电商 Agent 测试</h2><p className="mt-1 text-sm text-ink-500">电商负责业务执行，测试平台独立判定。目标、版本、证据和复核记录明确关联。</p></div>
      <Btn size="sm" v="secondary" disabled={targets.loading || health.loading || datasets.loading} onClick={() => setRevision(value => value + 1)}>刷新连接与数据集</Btn>
    </header>
    {targets.error && <Card><p role="alert" className="text-sm text-red-600">目标配置加载失败：{targets.error}</p></Card>}
    <AgentTargetPanel pid={pid} targets={targets.data?.items ?? []} targetId={target?.id ?? ""} canManage={canManage}
      onSelect={id => update({ target: id })} onSaved={item => { setRevision(value => value + 1); update({ target: item.id }); }} />
    {target && <Card title="被测服务状态">
      {health.loading ? <p className="text-xs text-ink-500">正在检查当前目标…</p> : health.error ? <p role="alert" className="text-sm text-red-600">连接失败：{health.error}</p> : currentHealth && <div className="flex flex-wrap gap-4 text-xs">
        <span>服务 <Tag t={currentHealth.ready ? "就绪" : "未就绪"} c={currentHealth.ready ? "blue" : "amber"} /></span>
        <span>模型 {currentHealth.llm.model || "未配置"} · {currentHealth.llm.configured ? "已配置" : "不可用"}</span>
        <span>RAG {currentHealth.rag.backend} · {currentHealth.rag.ready ? "索引就绪" : "未就绪"}</span>
        <span>Trace {currentHealth.trace.backend}</span><span className="text-ink-400">就绪不代表测评通过</span>
      </div>}
    </Card>}
    <nav aria-label="Agent 测试视图" className="flex gap-4 border-b border-line">{TABS.map(item => <button key={item.key} aria-current={tab === item.key ? "page" : undefined} onClick={() => update({ tab: item.key })} className={`border-b-2 px-1 py-3 text-sm ${tab === item.key ? "border-brand-500 font-medium text-brand-600" : "border-transparent text-ink-500"}`}>{item.label}</button>)}</nav>
    {tab === "verify" && <>
      {datasets.error && <p role="alert" className="text-sm text-red-600">数据集加载失败：{datasets.error}</p>}
      <AgentEvalVerify pid={pid} targetId={target?.id ?? ""} canRun={canRun} datasets={datasets.data?.items ?? []} sourceRunId={params.get("source") || undefined}
        onSubmitted={run => { setRevision(value => value + 1); update({ tab: "runs", run: run.id, source: "" }); }} />
    </>}
    {tab === "chat" && <AgentRealCall key={`${target?.id}:${target?.revision}`} pid={pid} targetId={target?.id ?? ""} canRun={canRun} />}
    {tab === "runs" && <AgentRunPanel pid={pid} selectedId={params.get("run") || ""} onSelect={id => update({ run: id })} refresh={revision}
      canReview={canReview} canRun={canRun} onRegression={id => update({ tab: "verify", source: id })} />}
  </div>;
}
