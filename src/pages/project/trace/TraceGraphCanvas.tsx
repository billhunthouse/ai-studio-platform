import { useEffect, useMemo, useRef, useState } from "react";
import {
  CARD_W, CARD_H, COL_GAP, ROW_GAP, TOP, REL_COLOR, NODE_COLOR, TYPE_CN, COLUMN_ORDER,
  type GraphNode, type GraphEdge, type Placed, type CanvasProps,
} from "./graphTypes";
import { FocusHintBar } from "./FocusHintBar";

// 对外保持兼容：GraphCanvasPage 仍从本模块导入类型与常量
export { NODE_COLOR, TYPE_CN, COLUMN_ORDER } from "./graphTypes";
export type { GraphNode, GraphEdge } from "./graphTypes";

/** 链路图谱画布：分层卡片图（自研 canvas）；拖拽平移、滚轮缩放、单击聚焦（仅焦点+一跳邻居）、双击/按钮进详情。 */
export function TraceGraphCanvas({
  nodes, edges, dimmed, onNodeClick, onNodeDoubleClick, canvasRefOut, colorMode = "type",
}: CanvasProps) {
  const innerRef = useRef<HTMLCanvasElement>(null);
  const canvasRef = canvasRefOut ?? innerRef;
  const [hover, setHover] = useState("");
  const [focusId, setFocusId] = useState("");
  const [selected, setSelected] = useState("");
  const [zoomLabel, setZoomLabel] = useState(1);
  const zoomControlRef = useRef<((factor: number) => void) | null>(null); // draw 在 effect 内，用 ref 暴露缩放
  const hoverRef = useRef("");
  const focusIdRef = useRef("");
  const selectedRef = useRef("");
  const dimmedRef = useRef(dimmed);
  useEffect(() => { dimmedRef.current = dimmed; }, [dimmed]);
  useEffect(() => { focusIdRef.current = focusId; }, [focusId]);

  // 聚焦：仅保留焦点节点 + 一跳邻居，无关节点与边从数据来源上剔除（而非半透明虚影）
  const focusScope = useMemo(() => {
    if (!focusId) return null;
    const keep = new Set<string>([focusId]);
    edges.forEach((e) => {
      if (e.source === focusId) keep.add(e.target);
      if (e.target === focusId) keep.add(e.source);
    });
    return keep;
  }, [focusId, edges]);

  // 分层布局：按列分组，列内按度数降序（高度数靠上，减少跨列交叉）
  const { placed, columns, width, height } = useMemo(() => {
    const scopeNodes = focusScope ? nodes.filter((n) => focusScope.has(n.id)) : nodes;
    const byCol = new Map<string, GraphNode[]>();
    scopeNodes.forEach((n) => byCol.set(n.type, [...(byCol.get(n.type) ?? []), n]));
    const cols = COLUMN_ORDER.filter((c) => byCol.has(c));
    const placedNodes: Placed[] = [];
    cols.forEach((col, ci) => {
      const list = (byCol.get(col) ?? []).sort((a, b) => b.degree - a.degree || a.name.localeCompare(b.name, "zh"));
      list.forEach((n, ri) => {
        placedNodes.push({ ...n, x: 16 + ci * (CARD_W + COL_GAP), y: TOP + ri * (CARD_H + ROW_GAP) });
      });
    });
    const maxRows = Math.max(1, ...cols.map((c) => (byCol.get(c) ?? []).length));
    return {
      placed: placedNodes,
      columns: cols,
      width: 16 + cols.length * (CARD_W + COL_GAP),
      height: TOP + maxRows * (CARD_H + ROW_GAP) + 16,
    };
  }, [nodes, focusScope]);

  const stateRef = useRef<{ points: Placed[]; edges: { a: Placed; b: Placed; e: GraphEdge }[]; zoom: number; offset: { x: number; y: number } }>({ points: [], edges: [], zoom: 1, offset: { x: 0, y: 0 } });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || placed.length === 0) return;
    const vw = canvas.clientWidth;
    const vh = canvas.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = vw * ratio;
    canvas.height = vh * ratio;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

    const byId = new Map(placed.map((p) => [p.id, p]));
    const links = edges
      .filter((e) => !focusScope || (focusScope.has(e.source) && focusScope.has(e.target)))
      .map((e) => ({ a: byId.get(e.source), b: byId.get(e.target), e }))
      .filter((l): l is { a: Placed; b: Placed; e: GraphEdge } => Boolean(l.a && l.b));
    // 视口自适应：聚焦时放大更多，并把焦点节点居中
    const focusing = Boolean(focusScope);
    const fit = Math.min((vw - 24) / width, focusing ? 2.6 : 1.6);
    const focal = focusing ? placed.find((p) => p.id === focusIdRef.current) : null;
    const offset = focal
      ? { x: vw / 2 - (focal.x + CARD_W / 2) * fit, y: vh / 2 - (focal.y + CARD_H / 2) * fit }
      : { x: Math.max(12, (vw - width * fit) / 2), y: 12 };
    stateRef.current = { points: placed, edges: links, zoom: fit, offset };
    setZoomLabel(fit);

    const adjacency = new Map<string, Set<string>>();
    for (const l of links) {
      adjacency.set(l.a.id, (adjacency.get(l.a.id) ?? new Set()).add(l.b.id));
      adjacency.set(l.b.id, (adjacency.get(l.b.id) ?? new Set()).add(l.a.id));
    }

    const draw = () => {
      const { points: ps, edges: es, zoom, offset } = stateRef.current;
      ctx.clearRect(0, 0, vw, vh);
      ctx.save();
      ctx.translate(offset.x, offset.y);
      ctx.scale(zoom, zoom);

      const focus = hoverRef.current || selectedRef.current;
      const focusSet = focus ? (adjacency.get(focus) ?? new Set()) : new Set<string>();
      const dimSet = dimmedRef.current;
      // 聚焦模式下，画布已只剩焦点及一跳邻居：不再用极淡虚线表示无关边（它们已被剔除）
      const focusing = Boolean(focusScope);

      // 边：贝塞尔曲线（右缘 → 左缘；同列/反向绕上方弧线）
      for (const l of es) {
        const inFocus = Boolean(focus) && (l.a.id === focus || l.b.id === focus);
        const dimEdge = !focusing && dimSet.size > 0 && !(dimSet.has(l.a.id) && dimSet.has(l.b.id));
        const isEntityChain = !REL_COLOR[l.e.relType];
        ctx.strokeStyle = inFocus
          ? "#4f46e5"
          : dimEdge
            ? "rgba(148,163,184,0.05)"
            : isEntityChain ? "rgba(148,163,184,0.35)" : (REL_COLOR[l.e.relType] ?? "#94a3b8");
        ctx.lineWidth = inFocus ? 1.4 : 0.8;
        ctx.setLineDash(l.e.status && l.e.status !== "confirmed" ? [5, 4] : []);
        const x1 = l.a.x + CARD_W; const y1 = l.a.y + CARD_H / 2;
        const x2 = l.b.x; const y2 = l.b.y + CARD_H / 2;
        ctx.beginPath();
        if (x2 > x1) {
          const mx = (x1 + x2) / 2;
          ctx.moveTo(x1, y1);
          ctx.bezierCurveTo(mx, y1, mx, y2, x2, y2);
        } else {
          const lift = 30 + Math.min(120, Math.abs(y2 - y1) / 4);
          ctx.moveTo(l.a.x + CARD_W / 2, l.a.y);
          ctx.bezierCurveTo(l.a.x + CARD_W / 2, l.a.y - lift, l.b.x + CARD_W / 2, l.b.y - lift, l.b.x + CARD_W / 2, l.b.y);
        }
        ctx.stroke();
      }
      ctx.setLineDash([]);

      // 列标题
      ctx.font = "600 11px sans-serif";
      columns.forEach((col, ci) => {
        ctx.fillStyle = "#64748b";
        ctx.fillText(`${TYPE_CN[col] ?? col}（${ps.filter((p) => p.type === col).length}）`,
          16 + ci * (CARD_W + COL_GAP), 22);
      });

      // 节点卡片
      for (const p of ps) {
        const isFocus = p.id === focus;
        const isNeighbor = focusSet.has(p.id);
        const dim = (dimSet.size > 0 && !dimSet.has(p.id)) || (Boolean(focus) && !isFocus && !isNeighbor);
        ctx.globalAlpha = dim ? 0.15 : 1;
        const color = colorMode === "coverage" && p.type === "api"
          ? (p.coverage?.status === "covered" ? "#10b981" : p.coverage?.status === "partial" ? "#f59e0b" : "#ef4444")
          : (NODE_COLOR[p.type] ?? "#94a3b8");
        ctx.fillStyle = "#ffffff";
        ctx.strokeStyle = isFocus ? "#4f46e5" : isNeighbor ? color : "#e2e8f0";
        ctx.lineWidth = isFocus ? 2 : 1;
        ctx.beginPath();
        ctx.roundRect(p.x, p.y, CARD_W, CARD_H, 8);
        ctx.fill();
        ctx.stroke();
        // 类型色条
        ctx.fillStyle = color;
        ctx.fillRect(p.x, p.y + 6, 3.5, CARD_H - 12);
        // 名称 + 副标题
        ctx.fillStyle = "#1e293b";
        ctx.font = "600 11px sans-serif";
        const name = p.name.length > 17 ? `${p.name.slice(0, 16)}…` : p.name;
        ctx.fillText(name, p.x + 12, p.y + 18);
        ctx.fillStyle = "#94a3b8";
        ctx.font = "9.5px monospace";
        const sub = p.subtitle.length > 26 ? `${p.subtitle.slice(0, 25)}…` : p.subtitle;
        ctx.fillText(sub, p.x + 12, p.y + 34);
        // 多来源互证标记
        if (p.sources.length > 1) {
          ctx.fillStyle = "#0f172a";
          ctx.beginPath();
          ctx.arc(p.x + CARD_W - 9, p.y + 9, 2.6, 0, Math.PI * 2);
          ctx.fill();
        }
        ctx.globalAlpha = 1;
      }
      ctx.restore();
    };
    draw();

    // 暴露缩放控制给工具条（按倍数缩放，以视口中心为锚点，保持焦点大致居中）
    zoomControlRef.current = (f: number) => {
      const st = stateRef.current, next = Math.max(0.15, Math.min(5, st.zoom * f));
      st.offset.x = vw / 2 - (vw / 2 - st.offset.x) * (next / st.zoom);
      st.offset.y = vh / 2 - (vh / 2 - st.offset.y) * (next / st.zoom);
      st.zoom = next; setZoomLabel(next); draw();
    };

    const toGraph = (event: MouseEvent) => {
      const rect = canvas.getBoundingClientRect();
      const { zoom, offset } = stateRef.current;
      return { x: (event.clientX - rect.left - offset.x) / zoom, y: (event.clientY - rect.top - offset.y) / zoom };
    };
    const hitOf = (event: MouseEvent) => {
      const { x, y } = toGraph(event);
      return stateRef.current.points.find((p) =>
        x >= p.x && x <= p.x + CARD_W && y >= p.y && y <= p.y + CARD_H);
    };

    let drag: { x: number; y: number } | null = null;
    let moved = false;
    const onDown = (event: MouseEvent) => { drag = { x: event.clientX, y: event.clientY }; moved = false; };
    const onMove = (event: MouseEvent) => {
      if (drag) {
        stateRef.current.offset.x += event.clientX - drag.x;
        stateRef.current.offset.y += event.clientY - drag.y;
        drag = { x: event.clientX, y: event.clientY };
        moved = true;
        draw();
        return;
      }
      const hit = hitOf(event);
      hoverRef.current = hit ? hit.id : "";
      setHover(hoverRef.current);
      canvas.style.cursor = hit ? "pointer" : "grab";
      draw();
    };
    const onUp = () => { drag = null; };
    const onClick = (event: MouseEvent) => {
      if (moved) return;  // 拖拽结束不算点击
      const hit = hitOf(event);
      selectedRef.current = hit ? hit.id : "";
      setSelected(selectedRef.current);
      // 单击切换聚焦：点已聚焦节点或空白处退出聚焦，点新节点进入聚焦
      const nextFocus = hit ? (focusIdRef.current === hit.id ? "" : hit.id) : "";
      focusIdRef.current = nextFocus;
      setFocusId(nextFocus);
      if (hit && onNodeClick) onNodeClick(hit);
      draw();
    };
    const onDblClick = (event: MouseEvent) => {
      const hit = hitOf(event);
      if (hit && onNodeDoubleClick) onNodeDoubleClick(hit);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && focusIdRef.current) {
        focusIdRef.current = "";
        setFocusId("");
        selectedRef.current = "";
        setSelected("");
        draw();
      }
    };
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      stateRef.current.zoom = Math.max(0.15, Math.min(5, stateRef.current.zoom * (event.deltaY > 0 ? 0.92 : 1.09)));
      setZoomLabel(stateRef.current.zoom);
      draw();
    };

    canvas.addEventListener("mousedown", onDown);
    canvas.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    canvas.addEventListener("click", onClick);
    canvas.addEventListener("dblclick", onDblClick);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    window.addEventListener("keydown", onKeyDown);
    return () => {
      canvas.removeEventListener("mousedown", onDown);
      canvas.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      canvas.removeEventListener("click", onClick);
      canvas.removeEventListener("dblclick", onDblClick);
      canvas.removeEventListener("wheel", onWheel);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [placed, edges, columns, width, colorMode, focusScope]); // eslint-disable-line react-hooks/exhaustive-deps

  const focusNode = nodes.find((n) => n.id === (hover || selected)) ?? null;
  const focusing = Boolean(focusId);
  return (
    <div className="relative">
      <canvas ref={canvasRef} className="h-[600px] w-full rounded-lg border border-ink-100 bg-white" />
      {focusing && (
        <FocusHintBar
          zoom={zoomLabel}
          onZoom={(factor) => zoomControlRef.current?.(factor)}
          onExit={() => { focusIdRef.current = ""; setFocusId(""); selectedRef.current = ""; setSelected(""); }}
        />
      )}
      {focusNode && (
        <div className="absolute left-2 top-2 max-w-[70%] rounded bg-ink-900/85 px-2.5 py-1.5 text-[10px] text-white">
          <span className="font-semibold">{TYPE_CN[focusNode.type] ?? focusNode.type} · {focusNode.name}</span>
          {focusNode.subtitle && <span className="ml-2 font-mono opacity-75">{focusNode.subtitle}</span>}
          <span className="ml-2 opacity-60">单击聚焦邻居 · 双击进详情</span>
          {onNodeDoubleClick && (
            <button className="ml-2 rounded bg-brand-500 px-2 py-0.5 hover:bg-brand-400" onClick={() => onNodeDoubleClick(focusNode)}>进详情</button>
          )}
        </div>
      )}
    </div>
  );
}
