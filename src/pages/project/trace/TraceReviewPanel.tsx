import { useEffect, useMemo, useRef, useState } from "react";
import { traceWorkspaceApi, type RelationMeta, type TraceRelation } from "@/api/trace";
import { useAsync } from "@/hooks/useAsync";
import { Btn, Card, Modal, Select, Table, Tag, Textarea } from "@/components/ui";
import { TRACE_TYPES } from "./workspaceState";

type Action = { kind: "confirm" | "reject"; items: TraceRelation[] };

export function TraceReviewPanel({ pid, revision, status, onStatus, canReview, metadata, onChanged, onOpen }: {
  pid: string; revision: number; status: "proposed" | "stale"; onStatus: (value: "proposed" | "stale") => void;
  canReview: boolean; metadata: RelationMeta[]; onChanged: (message?: string) => void; onOpen: (type: string, id: string) => void;
}) {
  const api = useMemo(() => traceWorkspaceApi(pid), [pid]);
  const [refresh, setRefresh] = useState(0);
  const { data, loading, error } = useAsync(() => api.pending(status), [api, status, revision, refresh], { total: 0, staleCount: 0, items: [] as TraceRelation[] });
  const [selected, setSelected] = useState<string[]>([]);
  const [action, setAction] = useState<Action | null>(null);
  const [checked, setChecked] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState("");
  const acting = useRef(false), alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => { setSelected([]); setAction(null); }, [status, revision]);
  const labels = Object.fromEntries(metadata.map(item => [item.type, item.label]));
  const selection = data.items.filter(item => selected.includes(item.relationId));
  function open(kind: Action["kind"], items: TraceRelation[]) {
    setAction({ kind, items }); setChecked(false); setReason(""); setActionError("");
  }
  async function apply() {
    if (!action || !canReview || acting.current || !checked || (action.kind === "reject" && !reason.trim())) return;
    acting.current = true; setBusy(true); setActionError("");
    try {
      if (action.kind === "reject") await api.reject(action.items[0].relationId, reason.trim());
      else if (action.items.length === 1) await api.confirm(action.items[0].relationId);
      else {
        const result = await api.batchConfirm(action.items.map(item => item.relationId));
        if (result.confirmed !== action.items.length) {
          if (alive.current) { setAction(null); onChanged(`已确认 ${result.confirmed}/${action.items.length} 条，部分关系状态已变化，请核对刷新后的结果。`); }
          return;
        }
      }
      if (alive.current) { setAction(null); setSelected([]); onChanged(); }
    } catch (e) { if (alive.current) setActionError(e instanceof Error ? e.message : "关系操作失败"); }
    finally { acting.current = false; if (alive.current) setBusy(false); }
  }
  return <>
    <Card title={status === "stale" ? "失效关系复核" : "扫描候选关系确认"} extra={<Btn v="secondary" size="sm" disabled={loading || busy} onClick={() => setRefresh(value => value + 1)}>刷新关系</Btn>}>
      <div className="mb-3 flex flex-wrap items-center gap-3">
        <Select aria-label="关系复核状态" value={status} disabled={busy} opts={[{ value: "proposed", label: "待确认候选" }, { value: "stale", label: "已失效待复核" }]}
          onChange={e => onStatus(e.target.value as "proposed" | "stale")} />
        <span className="text-xs text-ink-500">{loading ? "加载中…" : `${data.total} 条`} · 仅确认后的关系计入追踪覆盖</span>
        <Btn size="sm" disabled={!canReview || loading || !!error || !selection.length || busy} onClick={() => open("confirm", selection)}>确认选中 {selection.length} 条</Btn>
      </div>
      {!canReview && <p className="mb-3 text-xs text-ink-500">当前角色可查看证据，关系复核需评审者、开发者或管理员权限。</p>}
      {error ? <p role="alert" className="text-sm text-red-600">{error}</p> : <Table loading={loading}
        cols={["选择", "关系与状态", "源 → 目标", "来源 / 置信度", "证据说明"]}
        rows={data.items.map(item => [
          <input type="checkbox" aria-label={`选择关系 ${item.relationId}`} disabled={!canReview || busy} checked={selected.includes(item.relationId)}
            onChange={e => setSelected(ids => e.target.checked ? [...ids, item.relationId] : ids.filter(id => id !== item.relationId))} />,
          <span className="space-x-2">{labels[item.relType] || item.relType}<Tag t={item.status === "stale" ? "需复核" : "待确认"} c="amber" /></span>,
          <div className="max-w-xs whitespace-normal break-all text-xs"><button className="text-brand-600 hover:underline" onClick={() => onOpen(item.src.type, item.src.id)}>{TRACE_TYPES[item.src.type]} · {item.src.id}</button><span className="px-2">→</span><button className="text-brand-600 hover:underline" onClick={() => onOpen(item.dst.type, item.dst.id)}>{TRACE_TYPES[item.dst.type]} · {item.dst.id}</button></div>,
          `${item.source} · ${item.confidence}%`, <span className="block max-w-xs whitespace-normal text-xs">{item.note || "暂无文字证据，请查看源/目标实体后再判断"}</span>,
        ])} actions={index => <><Btn size="sm" v="secondary" disabled={!canReview || busy} onClick={() => open("confirm", [data.items[index]])}>核对并确认</Btn><Btn size="sm" v="danger" disabled={!canReview || busy} onClick={() => open("reject", [data.items[index]])}>驳回</Btn></>}
        empty={status === "stale" ? "暂无失效关系需要复核" : "暂无待确认候选关系"} />}
    </Card>
    <Modal open={!!action} title={action?.kind === "reject" ? "驳回追踪关系" : "确认追踪关系"} width="max-w-2xl" onClose={() => { if (!busy) setAction(null); }} footer={<>
      <Btn v="ghost" disabled={busy} onClick={() => setAction(null)}>关闭</Btn><Btn loading={busy} disabled={!checked || (action?.kind === "reject" && !reason.trim())} onClick={() => void apply()}>{action?.kind === "reject" ? "确认驳回" : "确认这些关系"}</Btn>
    </>}>
      <div className="space-y-3 text-xs">
        <p>仅提交本次选中的 {action?.items.length ?? 0} 条关系；确认不代表业务已通过测试。</p>
        {action?.items.map(item => <div key={item.relationId} className="rounded border border-line p-3"><p className="break-all">{item.src.id} → {item.dst.id}</p><p className="mt-1">{labels[item.relType] || item.relType} · {item.source} · {item.status}</p><p className="mt-1 whitespace-pre-wrap">{item.note || "缺少文字证据，请核对源/目标实体。"}</p></div>)}
        {action?.kind === "reject" && <Textarea aria-label="驳回关联原因" className="w-full" value={reason} disabled={busy} onChange={e => setReason(e.target.value)} placeholder="填写驳回依据" />}
        <label className="flex items-start gap-2"><input type="checkbox" aria-label="已核对关系依据" checked={checked} disabled={busy} onChange={e => setChecked(e.target.checked)} />已核对源实体、目标实体和关联依据，确认本次操作。</label>
        {actionError && <p role="alert" className="text-red-600">{actionError}</p>}
      </div>
    </Modal>
  </>;
}
