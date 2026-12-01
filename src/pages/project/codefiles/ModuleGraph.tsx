import type { ModuleDeps } from "@/api/types";

/** 模块依赖（SVG）：圆大小=方法数、线粗=依赖次数；循环依赖标红并单列。 */
export function ModuleGraph({ data }: { data: ModuleDeps }) {
  const width = 520;
  const height = 320;
  const centerX = width / 2;
  const centerY = height / 2;
  const radius = Math.min(width, height) * 0.34;
  const modules = data.modules.slice(0, 24);
  const positions = new Map<string, { x: number; y: number; r: number }>();
  const maxMethods = Math.max(1, ...modules.map((m) => m.methods));
  modules.forEach((m, index) => {
    const angle = (index / Math.max(1, modules.length)) * Math.PI * 2 - Math.PI / 2;
    positions.set(m.module, {
      x: centerX + Math.cos(angle) * radius,
      y: centerY + Math.sin(angle) * radius,
      r: 12 + (m.methods / maxMethods) * 16,
    });
  });
  const cycleSet = new Set(data.cycles.flat());
  const maxCount = Math.max(1, ...data.edges.map((e) => e.count));

  return (
    <div className="rounded-lg border border-ink-100 p-2">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-72 w-full">
        <defs>
          <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" fill="#94a3b8" />
          </marker>
          <marker id="arrow-cycle" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto">
            <path d="M0,0 L10,5 L0,10 z" fill="#ef4444" />
          </marker>
        </defs>
        {data.edges.map((edge) => {
          const from = positions.get(edge.from);
          const to = positions.get(edge.to);
          if (!from || !to) return null;
          const inCycle = cycleSet.has(edge.from) && cycleSet.has(edge.to);
          const strokeWidth = 0.8 + (edge.count / maxCount) * 2.4;
          return (
            <g key={`${edge.from}->${edge.to}`}>
              <line x1={from.x} y1={from.y} x2={to.x} y2={to.y}
                stroke={inCycle ? "#ef4444" : "#94a3b8"} strokeWidth={strokeWidth} strokeOpacity={0.6}
                markerEnd={inCycle ? "url(#arrow-cycle)" : "url(#arrow)"} />
              <title>{`${edge.from} → ${edge.to}（${edge.count} 次）`}</title>
            </g>
          );
        })}
        {modules.map((m) => {
          const pos = positions.get(m.module)!;
          return (
            <g key={m.module}>
              <circle cx={pos.x} cy={pos.y} r={pos.r} fill="#eef2ff" stroke={cycleSet.has(m.module) ? "#ef4444" : "#6366f1"} />
              <text x={pos.x} y={pos.y + 3} textAnchor="middle" fontSize="10.5" fill="#4338ca">{m.module.split("/").pop()}</text>
              <title>{`${m.module}\n${m.methods} 方法 · ${m.files} 文件`}</title>
            </g>
          );
        })}
      </svg>
      {data.cycles.length > 0 && (
        <div className="mt-1 text-[11px] text-rose-600">
          循环依赖 {data.cycles.length} 组（强连通分量，组内互相可达，不等于两两直连）：
          {data.cycles.map((c) => c.join(" / ")).join("；")}
        </div>
      )}
      <div className="mt-1 text-[10px] text-ink-400">{data.note}</div>
    </div>
  );
}