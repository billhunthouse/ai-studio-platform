import { useEffect, useRef, useState } from "react";
import type { CodeGraph } from "@/api/types";

interface Props {
  graph: CodeGraph;
  colorMode: "test" | "dir";
  onNodeClick: (methodId: string) => void;
}

interface Point {
  id: string;
  x: number;
  y: number;
  vx: number;
  vy: number;
  entry: boolean;
  covered: boolean;
  color: string;
  fanIn: number;
}

const PALETTE = ["#6366f1", "#0ea5e9", "#10b981", "#f59e0b", "#ef4444", "#8b5cf6", "#14b8a6", "#f97316"];

/** 二维力导向「星图」（自研 canvas，无 3D/图表库）：节点=函数、边=调用。 */
export function ForceGraph({ graph, colorMode, onNodeClick }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [hover, setHover] = useState<string>("");
  const [showAllEdges, setShowAllEdges] = useState(false);
  const showAllEdgesRef = useRef(false);
  const hoverRef = useRef("");
  useEffect(() => { showAllEdgesRef.current = showAllEdges; }, [showAllEdges]);
  const stateRef = useRef<{ points: Point[]; edges: { a: Point; b: Point }[]; zoom: number; offset: { x: number; y: number } }>({
    points: [], edges: [], zoom: 1, offset: { x: 0, y: 0 },
  });

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || graph.nodes.length === 0) return;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);

    const dirOf = (file: string) => file.split("/").slice(0, 2).join("/") || "(root)";
    const dirs = Array.from(new Set(graph.nodes.map((n) => dirOf(n.file))));
    const points: Point[] = graph.nodes.map((node, index) => {
      const angle = (index / Math.max(1, graph.nodes.length)) * Math.PI * 2;
      const radius = Math.min(width, height) * 0.32;
      const color = colorMode === "test"
        ? node.covered ? (node.directTest ? "#10b981" : "#34d399") : "#f59e0b"
        : PALETTE[Math.max(0, dirs.indexOf(dirOf(node.file))) % PALETTE.length];
      return {
        id: node.id, x: width / 2 + Math.cos(angle) * radius, y: height / 2 + Math.sin(angle) * radius,
        vx: 0, vy: 0, entry: node.entry, covered: node.covered, color, fanIn: node.fanIn,
      };
    });
    const byId = new Map(points.map((p) => [p.id, p]));
    const edges = graph.edges
      .map((e) => ({ a: byId.get(e.source), b: byId.get(e.target) }))
      .filter((e): e is { a: Point; b: Point } => Boolean(e.a && e.b));
    stateRef.current = { points, edges, zoom: 1, offset: { x: 0, y: 0 } };

    // 力导向迭代（限 300 次，节点上限 300，O(n²) 可接受）
    const iterations = 300;
    const repulsion = 3200;
    const spring = 0.006;
    const centerPull = 0.004;
    for (let step = 0; step < iterations; step += 1) {
      for (let i = 0; i < points.length; i += 1) {
        for (let j = i + 1; j < points.length; j += 1) {
          const a = points[i];
          const b = points[j];
          let dx = a.x - b.x;
          let dy = a.y - b.y;
          let dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
          if (dist > 260) continue;
          const force = repulsion / (dist * dist);
          dx = (dx / dist) * force;
          dy = (dy / dist) * force;
          a.vx += dx; a.vy += dy; b.vx -= dx; b.vy -= dy;
        }
      }
      for (const edge of edges) {
        const dx = edge.b.x - edge.a.x;
        const dy = edge.b.y - edge.a.y;
        edge.a.vx += dx * spring; edge.a.vy += dy * spring;
        edge.b.vx -= dx * spring; edge.b.vy -= dy * spring;
      }
      for (const p of points) {
        p.vx += (width / 2 - p.x) * centerPull;
        p.vy += (height / 2 - p.y) * centerPull;
        p.x += p.vx; p.y += p.vy;
        p.vx *= 0.9; p.vy *= 0.9;
        // 软边界：碰到边缘反弹而不是贴边堆积
        if (p.x < 20) { p.x = 20; p.vx = Math.abs(p.vx) * 0.5; }
        if (p.x > width - 20) { p.x = width - 20; p.vx = -Math.abs(p.vx) * 0.5; }
        if (p.y < 20) { p.y = 20; p.vy = Math.abs(p.vy) * 0.5; }
        if (p.y > height - 20) { p.y = height - 20; p.vy = -Math.abs(p.vy) * 0.5; }
      }
    }

    // 视口自适应：按包围盒缩放并居中，避免图被挤在角落
    const xs = points.map((p) => p.x);
    const ys = points.map((p) => p.y);
    const minX = Math.min(...xs); const maxX = Math.max(...xs);
    const minY = Math.min(...ys); const maxY = Math.max(...ys);
    const spanX = Math.max(1, maxX - minX); const spanY = Math.max(1, maxY - minY);
    const fit = Math.min((width - 80) / spanX, (height - 80) / spanY, 2.2);
    const fitState = {
      zoom: fit,
      offset: {
        x: width / 2 - ((minX + maxX) / 2) * fit,
        y: height / 2 - ((minY + maxY) / 2) * fit,
      },
    };

    const draw = () => {
      const { points: ps, edges: es, zoom, offset } = stateRef.current;
      ctx.clearRect(0, 0, width, height);
      ctx.save();
      ctx.translate(offset.x, offset.y);
      ctx.scale(zoom, zoom);
      const focus = hoverRef.current;
      const drawEdge = (edge: { a: Point; b: Point }, strong: boolean) => {
        ctx.strokeStyle = strong
          ? "rgba(99,102,241,0.55)"
          : showAllEdgesRef.current ? "rgba(148,163,184,0.28)" : "rgba(148,163,184,0.07)";
        ctx.lineWidth = strong ? 1.1 : 0.7;
        ctx.beginPath();
        ctx.moveTo(edge.a.x, edge.a.y);
        ctx.lineTo(edge.b.x, edge.b.y);
        ctx.stroke();
      };
      for (const edge of es) drawEdge(edge, false);
      if (focus) {
        for (const edge of es) {
          if (edge.a.id === focus || edge.b.id === focus) drawEdge(edge, true);
        }
      }
      for (const p of ps) {
        const radius = (p.entry ? 5 : 3) + Math.min(6, Math.log2(p.fanIn + 1) * 1.6);
        ctx.beginPath();
        ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
        ctx.fillStyle = p.color;
        ctx.fill();
        if (p.entry) {
          ctx.strokeStyle = "#1e293b";
          ctx.lineWidth = 1.2;
          ctx.stroke();
        }
        if (p.id === focus) {
          ctx.strokeStyle = "#4f46e5";
          ctx.lineWidth = 1.6;
          ctx.beginPath();
          ctx.arc(p.x, p.y, radius + 3, 0, Math.PI * 2);
          ctx.stroke();
        }
      }
      ctx.restore();
    };
    stateRef.current = { points, edges, zoom: fitState.zoom, offset: fitState.offset };
    draw();

    const toGraph = (event: MouseEvent) => {
      const rect = canvas.getBoundingClientRect();
      const { zoom, offset } = stateRef.current;
      return { x: (event.clientX - rect.left - offset.x) / zoom, y: (event.clientY - rect.top - offset.y) / zoom };
    };
    let drag: { x: number; y: number } | null = null;

    const onDown = (event: MouseEvent) => { drag = { x: event.clientX, y: event.clientY }; };
    const onMove = (event: MouseEvent) => {
      if (drag) {
        stateRef.current.offset.x += event.clientX - drag.x;
        stateRef.current.offset.y += event.clientY - drag.y;
        drag = { x: event.clientX, y: event.clientY };
        draw();
        return;
      }
      const { x, y } = toGraph(event);
      const hit = stateRef.current.points.find((p) => Math.hypot(p.x - x, p.y - y) < 9);
      hoverRef.current = hit ? hit.id : "";
      setHover(hit ? hit.id : "");
      draw();
      canvas.style.cursor = hit ? "pointer" : "grab";
    };
    const onUp = () => { drag = null; };
    const onClick = (event: MouseEvent) => {
      const { x, y } = toGraph(event);
      const hit = stateRef.current.points.find((p) => Math.hypot(p.x - x, p.y - y) < 9);
      if (hit) onNodeClick(hit.id);
    };
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      const next = Math.max(0.4, Math.min(3, stateRef.current.zoom * (event.deltaY > 0 ? 0.9 : 1.1)));
      stateRef.current.zoom = next;
      draw();
    };

    canvas.addEventListener("mousedown", onDown);
    canvas.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    canvas.addEventListener("click", onClick);
    canvas.addEventListener("wheel", onWheel, { passive: false });
    return () => {
      canvas.removeEventListener("mousedown", onDown);
      canvas.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
      canvas.removeEventListener("click", onClick);
      canvas.removeEventListener("wheel", onWheel);
    };
  }, [graph, colorMode]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="relative">
      <canvas ref={canvasRef} className="h-[520px] w-full rounded-lg border border-ink-100 bg-white" />
      {hover && (
        <div className="pointer-events-none absolute left-2 top-2 max-w-[70%] truncate rounded bg-ink-900/80 px-2 py-1 font-mono text-[10px] text-white">
          {hover}
        </div>
      )}
      <div className="mt-1 flex items-center gap-3 text-[10px] text-ink-400">
        <button onClick={() => setShowAllEdges((v) => !v)}
          className={`rounded border px-1.5 py-0.5 ${showAllEdges ? "border-brand-300 text-brand-600" : "border-ink-200 text-ink-500"}`}>
          {showAllEdges ? "已显示全部连线" : "显示全部连线"}
        </button>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-500" />有测试（深=直接）</span>
        <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" />无测试</span>
        <span className="flex items-center gap-1"><span className="h-2.5 w-2.5 rounded-full border border-ink-700 bg-white" />接口入口</span>
        <span>拖拽平移 · 滚轮缩放 · 点击节点看详情</span>
      </div>
    </div>
  );
}