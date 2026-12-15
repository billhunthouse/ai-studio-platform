import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { traceWorkspaceApi, type TraceDetail, type TraceRelation, type TraceSearchHit } from "@/api/trace";
import type { Requirement } from "@/api/types";
import { Btn, Field, Input, Modal, Select, Tag, Textarea } from "@/components/ui";
import { traceHref } from "@/lib/traceLinks";
import { existingRequirementLink } from "./workspaceState";

export function TraceLinkModal({ pid, requirement, canEdit, canReview, returnTo, onClose, onSaved }: {
  pid: string; requirement: Requirement; canEdit: boolean; canReview: boolean; returnTo: string;
  onClose: () => void; onSaved: () => void;
}) {
  const api = useMemo(() => traceWorkspaceApi(pid), [pid]);
  const navigate = useNavigate();
  const [type, setType] = useState<"page" | "api">("page");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<TraceSearchHit[]>([]);
  const [searched, setSearched] = useState(false);
  const [truncated, setTruncated] = useState(false);
  const [selected, setSelected] = useState<TraceSearchHit | null>(null);
  const [detail, setDetail] = useState<TraceDetail | null>(null);
  const [relations, setRelations] = useState<TraceRelation[]>([]);
  const [searching, setSearching] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [checked, setChecked] = useState(false);
  const alive = useRef(true), generation = useRef(0), acting = useRef(false);
  useEffect(() => { alive.current = true; return () => { alive.current = false; generation.current++; }; }, []);
  const existing = selected ? existingRequirementLink(relations, requirement.id, selected.type, selected.id) : undefined;
  const reviewExisting = existing?.status === "proposed" || existing?.status === "stale";
  const permitted = reviewExisting ? canReview : canEdit;
  const canSave = !!selected && !!detail && !loadingDetail && !busy && checked && permitted
    && existing?.status !== "confirmed" && (reviewExisting || note.trim().length >= 5);

  function invalidate() {
    generation.current++; setHits([]); setSelected(null); setDetail(null); setRelations([]);
    setChecked(false); setSearched(false); setTruncated(false); setError(""); setSearching(false); setLoadingDetail(false);
  }
  async function search() {
    if (!query.trim() || busy) return;
    const token = ++generation.current;
    setSearching(true); setError(""); setHits([]); setSearched(false); setSelected(null); setDetail(null); setChecked(false); setLoadingDetail(false);
    try {
      const result = await api.search(query.trim(), type);
      if (alive.current && token === generation.current) {
        setHits(result.hits.filter(hit => hit.type === type)); setTruncated(result.truncated); setSearched(true);
      }
    } catch (e) { if (alive.current && token === generation.current) setError(e instanceof Error ? e.message : "搜索失败"); }
    finally { if (alive.current && token === generation.current) setSearching(false); }
  }
  async function choose(hit: TraceSearchHit) {
    const token = ++generation.current;
    setSelected(hit); setDetail(null); setRelations([]); setChecked(false); setNote(""); setError(""); setLoadingDetail(true);
    try {
      const [entity, linked] = await Promise.all([api.detail(hit.type, hit.id), api.relations(requirement.id)]);
      if (alive.current && token === generation.current) { setDetail(entity); setRelations(linked.items); }
    } catch (e) { if (alive.current && token === generation.current) setError(e instanceof Error ? e.message : "证据加载失败"); }
    finally { if (alive.current && token === generation.current) setLoadingDetail(false); }
  }
  async function save() {
    if (!canSave || !selected || acting.current) return;
    acting.current = true; setBusy(true); setError("");
    try {
      if (reviewExisting && existing) await api.confirm(existing.relationId);
      else await api.create({ src_type: "requirement", src_id: requirement.id,
        rel_type: type === "page" ? "SPLITS_INTO" : "TRIGGERS", dst_type: type, dst_id: selected.id, note: note.trim() });
      if (alive.current) onSaved();
    } catch (e) { if (alive.current) setError(e instanceof Error ? e.message : "保存关联失败"); }
    finally { acting.current = false; if (alive.current) setBusy(false); }
  }
  const entity = detail?.entity ?? {};
  return <Modal open title={`补充追踪关联 · ${requirement.id}`} width="max-w-3xl" onClose={() => { if (!busy) onClose(); }} footer={<>
    <Btn v="ghost" disabled={busy} onClick={onClose}>取消</Btn>
    <Btn disabled={!canSave} loading={busy} onClick={() => void save()}>{reviewExisting ? "确认已有关系" : "确认并建立关联"}</Btn>
  </>}>
    <div className="space-y-4 text-xs">
      <p className="font-medium">{requirement.title}</p>
      <p className="text-ink-500">选择当前项目已登记的页面或接口。代码和数据表通过接口链路追踪；人工确认仅表示关联成立，不等于功能已实现或测试通过。</p>
      <div className="flex flex-wrap gap-2">
        <Select aria-label="关联资产类型" value={type} disabled={busy} opts={[{ value: "page", label: "功能页面" }, { value: "api", label: "接口" }]}
          onChange={e => { invalidate(); setType(e.target.value as "page" | "api"); }} />
        <Input aria-label="搜索关联资产" placeholder="输入页面名称、接口路径或业务关键词" className="min-w-48 flex-1" value={query} disabled={busy}
          onChange={e => { invalidate(); setQuery(e.target.value); }} onKeyDown={e => { if (e.key === "Enter") void search(); }} />
        <Btn v="secondary" disabled={!query.trim() || busy || searching} loading={searching} onClick={() => void search()}>搜索资产</Btn>
      </div>
      {error && <p role="alert" className="text-red-600">{error}</p>}
      {searched && !hits.length && <p>没有匹配的{type === "page" ? "页面" : "接口"}。可调整关键词，或先在仓库接入扫描登记资产。</p>}
      {truncated && <p className="text-amber-700">搜索证据已截断，请使用更具体的关键词。</p>}
      {hits.length > 0 && <div className="max-h-44 space-y-1 overflow-auto rounded border border-line p-2" aria-label="关联资产搜索结果">
        {hits.map(hit => <button key={`${hit.type}:${hit.id}`} disabled={busy} aria-pressed={selected?.id === hit.id}
          className={`w-full rounded px-3 py-2 text-left ${selected?.id === hit.id ? "bg-brand-50 text-brand-700" : "hover:bg-ink-50"}`}
          onClick={() => void choose(hit)}><span className="block font-medium">{hit.name}</span><span className="block break-all font-mono text-[10px] text-ink-500">{hit.id}</span></button>)}
      </div>}
      {loadingDetail && <p>正在加载资产证据与现有关系…</p>}
      {selected && detail && <div className="space-y-2 rounded border border-line p-3">
        <div className="flex flex-wrap items-center gap-2"><b>{selected.name}</b><Tag t={existing ? `已有关系 · ${existing.status}` : "尚未关联"} c={existing?.status === "confirmed" ? "blue" : "amber"} /></div>
        <p className="break-all">资产：{String(entity.name || entity.summary || entity.path || selected.id)}</p>
        <p>状态：{String(entity.status || "未标明")} · 来源：{detail.sources?.join("、") || String(entity.source || "未标明")}</p>
        {entity.description ? <p className="whitespace-pre-wrap">{String(entity.description)}</p> : null}
        {detail.extra.implementations?.map(item => <p className="break-all font-mono text-[10px]" key={`${item.filePath}:${item.entryPoint}`}>{item.filePath} · {item.entryPoint}</p>)}
        <p>已确认上游 {detail.relations.upstream.length} 项，下游 {detail.relations.downstream.length} 项</p>
        {existing?.note && <p className="whitespace-pre-wrap">关系依据：{existing.note}</p>}
        <Btn v="ghost" size="sm" disabled={busy} onClick={() => navigate(traceHref(selected.type, selected.id, pid), { state: { traceReturnTo: returnTo } })}>查看资产追踪详情</Btn>
        {existing?.status === "confirmed" ? <p>该关系已确认，无需重复创建。</p> : <>
          {!reviewExisting && <Field label="关联依据（至少 5 字）"><Textarea aria-label="关联依据" rows={3} className="w-full" value={note} disabled={busy} onChange={e => setNote(e.target.value)} placeholder="说明该页面或接口如何支撑此需求" /></Field>}
          <label className="flex items-start gap-2"><input type="checkbox" aria-label="已核对关联证据" checked={checked} disabled={busy || !permitted} onChange={e => setChecked(e.target.checked)} />我已核对需求与资产证据，确认这条关联成立。</label>
          {!permitted && <p className="text-amber-700">当前角色无此操作权限，请由项目开发者/管理员{reviewExisting ? "或评审者" : ""}处理。</p>}
        </>}
      </div>}
    </div>
  </Modal>;
}
