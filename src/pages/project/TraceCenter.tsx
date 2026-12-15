import { useMemo, useState } from "react";
import { useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { traceWorkspaceApi, type MatrixRow, type RelationMeta } from "@/api/trace";
import type { Requirement } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Icon, Input, Select, Stat, Table, Tag } from "@/components/ui";
import { traceHref } from "@/lib/traceLinks";
import { TraceChainView } from "./trace/TraceChainView";
import { TraceLinkModal } from "./trace/TraceLinkModal";
import { TraceReviewPanel } from "./trace/TraceReviewPanel";
import { filterTraceRequirements, TRACE_TABS, TRACE_TYPES, traceTab, type TraceTab } from "./trace/workspaceState";

const STATUS_OPTIONS = ["全部状态", "待解析", "解析中", "已解析", "待评审", "已完成", "已驳回"];
const PRIORITY_OPTIONS = ["全部优先级", "P0", "P1", "P2"];

export function TraceCenter() {
  const { pid } = useParams<{ pid: string }>();
  return pid ? <TraceWorkspace key={pid} pid={pid} /> : null;
}

function TraceWorkspace({ pid }: { pid: string }) {
  const { projectId, projectRole, isAdmin, toast } = useApp();
  const navigate = useNavigate(), location = useLocation();
  const [params, setParams] = useSearchParams();
  const [revision, setRevision] = useState(0);
  const [linkTarget, setLinkTarget] = useState<Requirement | null>(null);
  const api = useMemo(() => traceWorkspaceApi(pid), [pid]);
  const canEdit = isAdmin || (projectId === pid && ["管理员", "开发者"].includes(projectRole));
  const canReview = isAdmin || (projectId === pid && ["管理员", "开发者", "评审者"].includes(projectRole));
  const tab = traceTab(params.get("tab"));
  const { data, loading, error } = useAsync(async () => {
    const [requirements, overview, matrix, meta] = await Promise.all([api.requirements(), api.overview(), api.matrix(), api.meta()]);
    return { requirements, overview, matrix, meta };
  }, [api, revision], null);
  const requirements = data?.requirements ?? [];
  const matrixRows = data?.matrix.rows ?? [];
  const selectedReq = params.get("requirement") || requirements[0]?.id || "";
  const hop = Math.max(0, Number(params.get("hop")) || 0);
  const impact = useAsync(() => tab === "chain" && selectedReq ? api.impact(selectedReq) : Promise.resolve(null), [api, tab, selectedReq, revision], null);
  const filtered = useMemo(() => filterTraceRequirements(requirements, matrixRows, params), [requirements, matrixRows, params]);
  const matrixMap = useMemo(() => new Map(matrixRows.map(row => [row.id, row])), [matrixRows]);
  const owners = useMemo(() => [...new Set(requirements.map(item => item.owner).filter(Boolean))].sort(), [requirements]);
  const currentPath = location.pathname + location.search;
  function update(values: Record<string, string>) {
    setParams(current => {
      const next = new URLSearchParams(current);
      for (const [key, value] of Object.entries(values)) value ? next.set(key, value) : next.delete(key);
      return next;
    }, { replace: true });
  }
  const selectTab = (next: TraceTab) => update({ tab: next === "overview" ? "" : next });
  const openEntity = (type: string, id: string) => navigate(traceHref(type, id, pid), { state: { traceReturnTo: currentPath } });
  const link = (id: string) => setLinkTarget(requirements.find(item => item.id === id) ?? null);
  const changed = (message = "关系已更新，正在刷新追踪覆盖与链路") => { setRevision(value => value + 1); setLinkTarget(null); toast(message); };
  const clearFilters = () => update({ q: "", status: "", priority: "", owner: "", coverage: "", scope: "" });
  const hasFilters = ["q", "status", "priority", "owner", "coverage", "scope"].some(key => !!params.get(key));
  const filters = <div className="mb-4 space-y-2 border-b border-line pb-4">
    <div className="flex flex-wrap items-center gap-2">
      <Input aria-label="搜索追踪需求" className="w-full sm:w-64" placeholder="搜索编号或需求名称" value={params.get("q") || ""} onChange={e => update({ q: e.target.value })} />
      <Select aria-label="筛选追踪状态" opts={STATUS_OPTIONS} value={params.get("status") || "全部状态"} onChange={e => update({ status: e.target.value === "全部状态" ? "" : e.target.value })} />
      <Select aria-label="筛选追踪优先级" opts={PRIORITY_OPTIONS} value={params.get("priority") || "全部优先级"} onChange={e => update({ priority: e.target.value === "全部优先级" ? "" : e.target.value })} />
      <Select aria-label="筛选追踪负责人" opts={["全部负责人", ...owners]} value={params.get("owner") || "全部负责人"} onChange={e => update({ owner: e.target.value === "全部负责人" ? "" : e.target.value })} />
      <Select aria-label="筛选追踪层级" value={params.get("scope") || ""} onChange={e => update({ scope: e.target.value })}
        opts={[{ value: "", label: "全部需求（含子需求）" }, { value: "main", label: "仅主需求" }, { value: "sub", label: "仅子需求" }]} />
      <Select aria-label="筛选关联缺口" value={params.get("coverage") || ""} onChange={e => update({ coverage: e.target.value })}
        opts={[{ value: "", label: "全部覆盖情况" }, { value: "missing", label: "存在追踪缺口" }, { value: "unlinked", label: "尚无已确认关联" }, { value: "complete", label: "四层已关联" }]} />
      {hasFilters && <Btn v="ghost" size="sm" onClick={clearFilters}>清除筛选</Btn>}
    </div>
    <p className="text-xs text-ink-500">{filtered.length} / {requirements.length} 条 · 覆盖仅统计已确认关系，不等于功能完成或测试通过。</p>
  </div>;

  return <div className="space-y-5">
    <header className="flex flex-wrap items-end justify-between gap-3 border-b border-line pb-4">
      <div><h2 className="text-xl font-semibold">需求到实现的追踪工作台</h2><p className="mt-1 text-sm text-ink-500">查看已确认链路、补齐关联、复核扫描候选和代码变更后的失效关系。</p></div>
      <div className="flex gap-2"><Btn v="secondary" size="sm" disabled={loading} onClick={() => setRevision(value => value + 1)}>刷新追踪数据</Btn><Btn size="sm" v="secondary" onClick={() => navigate(`/project/${pid}/repos`)}>接入 / 扫描仓库</Btn></div>
    </header>
    <nav className="flex gap-5 overflow-x-auto border-b border-line" aria-label="需求追踪视图">
      {TRACE_TABS.map(item => <button key={item.key} aria-current={tab === item.key ? "page" : undefined} onClick={() => selectTab(item.key)}
        className={`whitespace-nowrap border-b-2 py-3 text-xs font-medium ${tab === item.key ? "border-brand-500 text-brand-600" : "border-transparent text-ink-500"}`}>
        {item.label}{item.key === "pending" && data ? ` (${data.overview.pendingRelationCount + data.overview.staleRelationCount})` : ""}
      </button>)}
    </nav>
    {error && <Card><p role="alert" className="text-sm text-red-600">追踪数据加载失败：{error}</p><p className="mt-2 text-xs text-ink-500">未将加载失败视为零覆盖。请重试刷新或检查服务。</p></Card>}
    {!error && (tab === "overview" || tab === "matrix") && <>
      {tab === "overview" && <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="需求总数" value={loading ? "—" : data?.overview.requirementTotal ?? "—"} tip="当前项目全部需求，含主需求与子需求。" />
        <Stat label="至少一层关联" value={loading || !data ? "—" : `${Math.round(data.overview.linkedRate * 100)}%`} tip="仅统计已确认且可达的页面、接口、代码或数据表关联；待确认与失效关系不计入。" />
        <button className="text-left" aria-label="查看待确认关系" onClick={() => update({ tab: "pending", relationStatus: "proposed" })}><Stat label="待确认" value={loading ? "—" : data?.overview.pendingRelationCount ?? "—"} tip="扫描候选需人工核对后才计入覆盖。点击处理。" /></button>
        <button className="text-left" aria-label="查看失效关系" onClick={() => update({ tab: "pending", relationStatus: "stale" })}><Stat label="失效待复核" value={loading ? "—" : data?.overview.staleRelationCount ?? "—"} tip="代码变化导致关联失效。点击核对证据后确认或驳回。" /></button>
      </div>}
      <Card title={tab === "overview" ? "需求追踪与缺口" : "追踪矩阵 · 需求 × 实现层"}>
        {filters}
        <Table loading={loading} cols={["需求", "优先级 / 状态", "负责人", "页面", "接口", "代码", "数据表", "覆盖 / 缺口"]}
          rows={filtered.map(item => {
            const row = matrixMap.get(item.id);
            return [<div className="w-56 whitespace-normal break-words"><div className="font-medium">{item.title}</div><div className="mt-1 font-mono text-[10px] text-ink-500">{item.id} · {item.parentId ? "子需求" : "主需求"}</div></div>,
              <span className="space-x-1"><Tag t={item.priority} /><Tag t={item.status} /></span>, item.owner || "—",
              row?.page ?? "—", row?.api ?? "—", row?.code_artifact ?? "—", row?.table ?? "—", <Coverage row={row} />];
          })} onRowClick={index => openEntity("requirement", filtered[index].id)} actions={index => <>
            <Btn v="secondary" size="sm" onClick={() => openEntity("requirement", filtered[index].id)}>查看追踪</Btn>
            <Btn v="ghost" size="sm" onClick={() => update({ tab: "chain", requirement: filtered[index].id, hop: "" })}>展开链路</Btn>
            <Btn v="secondary" size="sm" disabled={!canEdit || loading} onClick={() => setLinkTarget(filtered[index])}>补关联</Btn>
            <Btn v="ghost" size="sm" onClick={() => navigate(`/project/${pid}/requirements/${encodeURIComponent(filtered[index].id)}`, { state: { requirementReturnTo: currentPath } })}>需求详情</Btn>
          </>} empty={hasFilters ? "没有匹配的需求，请调整筛选" : "当前项目还没有需求"}
          emptyAction={hasFilters ? <Btn v="ghost" onClick={clearFilters}>清除筛选</Btn> : <Btn v="secondary" onClick={() => navigate(`/project/${pid}/requirements`)}>新建或挖掘需求</Btn>} />
      </Card>
    </>}
    {!error && tab === "chain" && <TraceChainView requirements={requirements} selected={selectedReq} onSelect={id => update({ requirement: id, hop: "" })}
      hop={hop} onHop={value => update({ hop: value ? String(value) : "" })} impact={impact.data} loading={loading || impact.loading} error={impact.error}
      metadata={data?.meta.items ?? []} onOpen={openEntity} onLink={link} canEdit={canEdit} />}
    {tab === "pending" && <TraceReviewPanel pid={pid} revision={revision} status={params.get("relationStatus") === "stale" ? "stale" : "proposed"}
      onStatus={value => update({ relationStatus: value })} canReview={canReview} metadata={data?.meta.items ?? []} onChanged={changed} onOpen={openEntity} />}
    {!error && tab === "semantics" && <RelationGuide metadata={data?.meta.items ?? []} loading={loading} />}
    {linkTarget && <TraceLinkModal key={linkTarget.id} pid={pid} requirement={linkTarget} canEdit={canEdit} canReview={canReview}
      returnTo={currentPath} onClose={() => setLinkTarget(null)} onSaved={changed} />}
  </div>;
}

function Coverage({ row }: { row?: MatrixRow }) {
  if (!row) return <span className="text-xs text-ink-500">尚无矩阵记录</span>;
  return <div className="max-w-44 whitespace-normal text-xs"><span>{row.coverage}%</span><p className={`mt-1 ${row.missing.length ? "text-amber-700" : "text-ink-500"}`}>
    {row.missing.length ? `缺少：${row.missing.map(type => TRACE_TYPES[type] || type).join("、")}` : "四层已有已确认关联"}</p></div>;
}

function RelationGuide({ metadata, loading }: { metadata: RelationMeta[]; loading: boolean }) {
  return <Card title="关联如何连接需求与实现"><p className="mb-4 text-xs text-ink-500">依据当前项目实际登记的实体与证据建立关系；扫描候选须复核，失效关系不参与覆盖统计。</p>
    {loading ? <p>正在加载关系说明…</p> : <div className="space-y-3">{metadata.map(item => <div className="rounded border border-line p-3" key={item.type}>
      <div className="flex items-center gap-2 text-sm"><b>{item.label}</b><Icon name="arrow-right" size={14} /><span>{TRACE_TYPES[item.to] || item.to}</span></div>
      <p className="mt-2 text-xs">{item.question}</p><p className="mt-1 text-xs text-ink-500">例：{item.example}</p>
    </div>)}</div>}
  </Card>;
}
