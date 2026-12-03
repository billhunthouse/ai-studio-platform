import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { traceApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { traceHref } from "@/lib/traceLinks";
import { downloadText } from "@/lib/download";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Tag } from "@/components/ui";
import { COLUMN_ORDER, NODE_COLOR, TYPE_CN, TraceGraphCanvas, type GraphNode } from "./TraceGraphCanvas";

const TYPE_ORDER = COLUMN_ORDER;

/** 实体层类型（可跳实体详情）；系统层类型跳系统拓扑页 */
const ENTITY_TYPES = new Set(["requirement", "page", "api", "code_artifact", "table"]);

/** 图谱画布：全项目 confirmed 关系的统一力导向视图（筛选/缩放/导出/点击进实体详情） */
export function GraphCanvasPage() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const { data, loading } = useAsync(
    () => traceApi.graph().catch(() => null), [projectId], null);
  const [hiddenTypes, setHiddenTypes] = useState<Set<string>>(new Set());
  const [service, setService] = useState("");
  const [query, setQuery] = useState("");
  const [colorMode, setColorMode] = useState<"type" | "coverage">("type");
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const services = useMemo(() => {
    const s = new Set<string>();
    (data?.nodes ?? []).forEach((n) => { if (n.service) s.add(n.service); });
    return [...s].sort();
  }, [data]);

  // 过滤：类型隐藏 + 服务筛选 + 搜索命中高亮（dimmed 反向）
  const visible = useMemo(() => {
    const nodes = (data?.nodes ?? []).filter((n) =>
      !hiddenTypes.has(n.type) && (!service || n.service === service));
    const ids = new Set(nodes.map((n) => n.id));
    const edges = (data?.edges ?? []).filter((e) => ids.has(e.source) && ids.has(e.target));
    return { nodes, edges };
  }, [data, hiddenTypes, service]);

  const dimmed = useMemo(() => {
    if (!query.trim()) return new Set<string>();
    const q = query.trim().toLowerCase();
    return new Set(visible.nodes
      .filter((n) => n.name.toLowerCase().includes(q) || n.subtitle.toLowerCase().includes(q))
      .map((n) => n.id));
  }, [query, visible.nodes]);

  const toggleType = (t: string) => {
    const next = new Set(hiddenTypes);
    if (next.has(t)) next.delete(t); else next.add(t);
    setHiddenTypes(next);
  };

  const exportPng = () => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const a = document.createElement("a");
    a.href = canvas.toDataURL("image/png");
    a.download = `图谱-${projectId}.png`;
    a.click();
  };

  const exportJson = () => {
    if (!data) return;
    downloadText(`图谱-${projectId}.json`, JSON.stringify(data, null, 2), "application/json");
  };

  // 单击由画布内部处理聚焦（仅显示焦点及一跳邻居），无需父组件干预；双击走 openDetail 进详情
  const openNode = (_n: GraphNode) => {};
  const openDetail = (n: GraphNode) => {
    // 实体层 → 实体详情；系统层 → 系统拓扑页
    if (ENTITY_TYPES.has(n.type)) navigate(traceHref(n.type, n.rawId ?? n.id, projectId));
    else navigate(`/project/${projectId}/trace/topology`);
  };

  return (
    <Card title="图谱画布"
      extra={<div className="flex items-center gap-2">
        <span className="text-[10px] text-ink-400">
          {data ? `${data.stats.nodes} 节点 · ${data.stats.edges} 边${data.truncated ? "（已按度数截断）" : ""}` : ""}
        </span>
        <Btn v="secondary" size="sm" onClick={exportPng}>导出 PNG</Btn>
        <Btn v="secondary" size="sm" onClick={exportJson}>导出 JSON</Btn>
      </div>}>
      {/* 筛选条 */}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        {TYPE_ORDER.map((t) => {
          const hidden = hiddenTypes.has(t);
          const count = (data?.nodes ?? []).filter((n) => n.type === t).length;
          return (
            <button key={t} onClick={() => toggleType(t)}
              className={`inline-flex items-center gap-1.5 rounded-md px-2 py-1 text-[11px] ring-1 ring-inset transition-colors ${
                hidden ? "bg-ink-50 text-ink-300 ring-ink-200" : "bg-white text-ink-700 ring-ink-200 hover:ring-brand-300"}`}>
              <span className="h-2 w-2 rounded-full" style={{ background: NODE_COLOR[t], opacity: hidden ? 0.3 : 1 }} />
              {TYPE_CN[t]} {count}
            </button>
          );
        })}
        <select value={service} onChange={(e) => setService(e.target.value)}
          className="h-7 rounded-md border border-ink-200 bg-white px-2 text-[11px] text-ink-600">
          <option value="">全部服务</option>
          {services.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <Input className="h-7 w-48 text-[11px]" placeholder="搜索节点名称（高亮）" value={query}
          onChange={(e) => setQuery(e.target.value)} />
        <button onClick={() => setColorMode(colorMode === "type" ? "coverage" : "type")}
          className={`h-7 rounded-md px-2 text-[11px] ring-1 ring-inset transition-colors ${
            colorMode === "coverage" ? "bg-brand-50 text-brand-700 ring-brand-300" : "bg-white text-ink-600 ring-ink-200 hover:ring-brand-300"}`}
          title="接口节点按用例覆盖状态着色：绿=已覆盖（有用例通过）/黄=有用例未通过/红=无用例">
          {colorMode === "coverage" ? "着色：覆盖率" : "着色：类型"}
        </button>
        <span className="text-[10px] text-ink-400">单击聚焦（仅显示该节点及一跳邻居，无关节点隐藏）· 双击/「进详情」跳转 · 点空白或 Esc 退出聚焦 · 拖拽平移 · 滚轮缩放</span>
      </div>

      {loading && <div className="py-16 text-center text-[12px] text-ink-400">图谱加载中…</div>}
      {!loading && (!data || data.nodes.length === 0) && (
        <Empty text="暂无 confirmed 的追溯关系：先在「待确认」完成建链" />
      )}
      {!loading && data && data.nodes.length > 0 && (
        <TraceGraphCanvas nodes={visible.nodes} edges={visible.edges} dimmed={dimmed}
          onNodeClick={openNode} onNodeDoubleClick={openDetail} canvasRefOut={canvasRef}
          colorMode={colorMode} />
      )}
      {/* 图例 */}
      <div className="mt-2 flex flex-wrap items-center gap-3 text-[10px] text-ink-400">
        {TYPE_ORDER.filter((t) => (data?.nodes ?? []).some((n) => n.type === t)).map((t) => (
          <span key={t} className="flex items-center gap-1">
            <span className="h-2 w-2 rounded-full" style={{ background: NODE_COLOR[t] }} />{TYPE_CN[t]}
          </span>
        ))}
        <span className="flex items-center gap-1">
          <span className="h-2.5 w-2.5 rounded-full border border-ink-700 bg-white" />多来源互证（文档+代码）
        </span>
        {colorMode === "coverage" && (
          <>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-500" />已覆盖</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" />有用例未通过</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-rose-500" />无用例</span>
          </>
        )}
      </div>
    </Card>
  );
}
