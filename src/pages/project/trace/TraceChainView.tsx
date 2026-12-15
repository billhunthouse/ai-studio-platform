import { Btn, Card, Icon, Select, Tag } from "@/components/ui";
import type { Requirement } from "@/api/types";
import type { RelationMeta, TraceImpact } from "@/api/trace";
import { TRACE_TYPES } from "./workspaceState";

export function TraceChainView({ requirements, selected, onSelect, hop, onHop, impact, loading, error, metadata, onOpen, onLink, canEdit }: {
  requirements: Requirement[]; selected: string; onSelect: (id: string) => void; hop: number; onHop: (hop: number) => void;
  impact: TraceImpact | null; loading: boolean; error: string | null; metadata: RelationMeta[];
  onOpen: (type: string, id: string) => void; onLink: (id: string) => void; canEdit: boolean;
}) {
  const shown = (impact?.items ?? []).filter(item => !hop || item.hop === hop);
  const levels = [...new Set(shown.map(item => item.hop))].sort((a, b) => a - b);
  const labels = Object.fromEntries(metadata.map(item => [item.type, item.label]));
  return <div className="space-y-4">
    <Card title="选择需求" extra={<Btn v="secondary" size="sm" disabled={!selected || !canEdit} onClick={() => onLink(selected)}>补关联</Btn>}>
      <div className="flex flex-wrap items-center gap-3">
        <Select aria-label="追踪链路需求" className="max-w-full md:w-96" value={selected} onChange={event => onSelect(event.target.value)}
          opts={[{ value: "", label: "请选择需求" }, ...requirements.map(item => ({ value: item.id, label: `${item.id} · ${item.title}` }))]} />
        <Select aria-label="追踪链路层级" value={String(hop)} onChange={event => onHop(Number(event.target.value))}
          opts={[{ value: "0", label: "全部层级" }, ...Array.from({ length: impact?.maxDepth ?? 0 }, (_, i) => ({ value: String(i + 1), label: `第 ${i + 1} 层` }))]} />
        {impact && <span className="text-xs text-ink-500">已确认可达实体 {impact.affectedCount} 项 · {impact.maxDepth} 层</span>}
        {impact?.crossDatabaseWarning && <Tag t="涉及跨库" c="amber" />}
      </div>
      <p className="mt-3 text-xs text-ink-500">按真实已确认关系逐层展开。点击节点查看接口契约、实现位置、数据表或上下游证据。</p>
    </Card>
    <Card title="已确认关联链路">
      {loading ? <p className="py-6 text-center text-xs text-ink-500">正在加载链路…</p>
        : error ? <p role="alert" className="text-sm text-red-600">{error}</p>
        : !selected ? <p className="py-6 text-center text-xs text-ink-500">请选择需求。</p>
        : !shown.length ? <div className="space-y-2 py-6 text-center text-xs text-ink-500"><p>当前需求尚无符合条件的已确认链路。</p><p>可补充页面/接口关联，或在“关系复核”中确认扫描候选；未确认关系不计入覆盖。</p></div>
        : <div className="space-y-4">{levels.map(level => <section key={level}>
          <h3 className="mb-2 text-xs font-semibold">第 {level} 层</h3>
          <div className="space-y-2">{shown.filter(item => item.hop === level).map((item, index) => <button key={`${item.type}:${item.id}:${index}`}
            onClick={() => onOpen(item.type, item.id)} className="flex w-full items-center gap-3 rounded-lg border border-line p-3 text-left hover:bg-brand-50">
            <span className="shrink-0 text-xs text-ink-500">{TRACE_TYPES[item.type] || item.type}</span>
            <span className="min-w-0 flex-1"><span className="block truncate text-sm font-medium">{item.name}</span><span className="block truncate font-mono text-[10px] text-ink-500">{item.id}</span></span>
            <span className="text-xs text-ink-500">{labels[item.relType] || item.relType}</span><Icon name="chevron-right" size={14} />
          </button>)}</div>
        </section>)}</div>}
      {impact?.truncated && <p className="mt-3 text-xs text-amber-700">链路达到遍历上限，仅显示已返回的部分；可进入实体详情继续查看。</p>}
    </Card>
  </div>;
}
