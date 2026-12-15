import { useMemo } from "react";
import type { TopologyGraph, TopologyLink, TopologyNode } from "@/api/trace";

/** 泳道顺序：前端应用 → 网关 → 微服务 → 系统（只渲染有节点的泳道） */
const LANE_ORDER: Array<{ kind: TopologyNode["kind"]; label: string }> = [
  { kind: "frontend_app", label: "前端应用" },
  { kind: "gateway", label: "网关" },
  { kind: "microservice", label: "微服务" },
  { kind: "system", label: "系统" },
];

const LINK_COLOR: Record<string, string> = {
  http_call: "#3b82f6", rpc: "#8b5cf6", mq_pub: "#f59e0b", mq_sub: "#f59e0b",
  event: "#eab308", gateway_route: "#14b8a6", config_key: "#94a3b8", cross_db_read: "#10b981",
};

const NODE_W = 196;
const NODE_H = 46;
const LANE_W = 268;
const NODE_GAP = 14;
const TOP = 44;

/** 同一对节点同一类型的多条边（如某前端调用某服务的 58 个接口）聚合为一条 + 数量徽标 */
interface AggLink {
  key: string;
  srcId: string;
  dstId: string;
  linkType: string;
  linkLabel: string;
  status: string;
  count: number;
  contracts: string[];
}

function aggregate(links: TopologyLink[]): AggLink[] {
  const map = new Map<string, AggLink>();
  for (const l of links) {
    const key = `${l.srcId}|${l.dstId}|${l.linkType}`;
    const agg = map.get(key);
    if (agg) {
      agg.count += 1;
      if (l.contract && agg.contracts.length < 6) agg.contracts.push(l.contract);
      if (agg.status !== "confirmed" && l.status === "confirmed") agg.status = "confirmed";
    } else {
      map.set(key, {
        key, srcId: l.srcId, dstId: l.dstId, linkType: l.linkType,
        linkLabel: l.linkLabel, status: l.status, count: 1,
        contracts: l.contract ? [l.contract] : [],
      });
    }
  }
  return [...map.values()];
}

/** 纯 SVG 分层泳道拓扑图：节点矩形 + 贝塞尔边（按类型着色，proposed 虚线）。 */
export function TopologyCanvas({
  graph,
  selected,
  onSelect,
}: {
  graph: TopologyGraph;
  selected: string;
  onSelect: (node: TopologyNode) => void;
}) {
  const lanes = useMemo(
    () => LANE_ORDER
      .map((l) => ({ ...l, nodes: graph.nodes.filter((n) => n.kind === l.kind) }))
      .filter((l) => l.nodes.length > 0),
    [graph.nodes],
  );

  const pos = useMemo(() => {
    const m = new Map<string, { x: number; y: number }>();
    lanes.forEach((lane, li) => {
      lane.nodes.forEach((n, ni) => {
        m.set(n.id, { x: li * LANE_W + 24, y: TOP + ni * (NODE_H + NODE_GAP) });
      });
    });
    return m;
  }, [lanes]);

  const nodeById = useMemo(() => {
    const m = new Map<string, TopologyNode>();
    graph.nodes.forEach((n) => m.set(n.id, n));
    return m;
  }, [graph.nodes]);

  const maxRows = Math.max(1, ...lanes.map((l) => l.nodes.length));
  const width = lanes.length * LANE_W + 24;
  const height = TOP + maxRows * (NODE_H + NODE_GAP) + 16;

  const aggLinks = useMemo(() => aggregate(graph.links), [graph.links]);

  const edgePath = (l: AggLink): string | null => {
    const a = pos.get(l.srcId);
    const b = pos.get(l.dstId);
    if (!a || !b) return null;
    const x1 = a.x + NODE_W;
    const y1 = a.y + NODE_H / 2;
    const x2 = b.x;
    const y2 = b.y + NODE_H / 2;
    if (x2 > x1) {
      const mx = (x1 + x2) / 2;
      return `M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`;
    }
    // 同泳道/反向：绕上方弧线
    const lift = 26 + Math.abs(y2 - y1) / 3;
    return `M ${a.x + NODE_W / 2} ${a.y} C ${a.x + NODE_W / 2} ${a.y - lift}, ${b.x + NODE_W / 2} ${b.y - lift}, ${b.x + NODE_W / 2} ${b.y}`;
  };

  return (
    <div className="overflow-x-auto">
      <svg width={Math.max(width, 480)} height={height} className="select-none">
        {/* 泳道背景与标题 */}
        {lanes.map((lane, li) => (
          <g key={lane.kind}>
            <rect x={li * LANE_W + 12} y={8} width={LANE_W - 24} height={height - 16}
              rx={10} className="fill-ink-50/60 stroke-ink-100" />
            <text x={li * LANE_W + 24} y={28} className="fill-ink-500" fontSize={11} fontWeight={600}>
              {lane.label}（{lane.nodes.length}）
            </text>
          </g>
        ))}

        {/* 边（同对节点同类型已聚合，数量徽标） */}
        {aggLinks.map((l) => {
          const d = edgePath(l);
          if (!d) return null;
          const color = LINK_COLOR[l.linkType] ?? "#94a3b8";
          const a = pos.get(l.srcId)!;
          const b = pos.get(l.dstId)!;
          const midX = (a.x + NODE_W + b.x) / 2;
          const midY = (a.y + b.y) / 2 + NODE_H / 2;
          return (
            <g key={l.key}>
              <path d={d} fill="none"
                stroke={color} strokeWidth={l.status === "confirmed" ? 1.6 : 1.2}
                strokeDasharray={l.status === "confirmed" ? undefined : "5 4"}
                opacity={0.75}>
                <title>{`${nodeById.get(l.srcId)?.name ?? l.srcId} → ${nodeById.get(l.dstId)?.name ?? l.dstId}\n${l.linkLabel}${l.count > 1 ? ` × ${l.count}` : ""}\n${l.contracts.join("\n")}`}</title>
              </path>
              {l.count > 1 && (
                <g transform={`translate(${midX},${midY})`}>
                  <rect x={-14} y={-8} width={28} height={15} rx={7} fill={color} opacity={0.92} />
                  <text textAnchor="middle" dominantBaseline="central" fontSize={9} fill="#fff" fontWeight={700}>
                    ×{l.count}
                  </text>
                </g>
              )}
            </g>
          );
        })}

        {/* 节点 */}
        {lanes.map((lane) =>
          lane.nodes.map((n) => {
            const p = pos.get(n.id)!;
            const active = selected === n.id;
            return (
              <g key={n.id} transform={`translate(${p.x},${p.y})`}
                onClick={() => onSelect(n)} className="cursor-pointer">
                <rect width={NODE_W} height={NODE_H} rx={8}
                  className={active ? "fill-brand-50 stroke-brand-500" : "fill-white stroke-ink-200 hover:stroke-brand-300"}
                  strokeWidth={active ? 2 : 1} />
                <text x={10} y={19} fontSize={12} fontWeight={600} className="fill-ink-800">
                  {n.name.length > 16 ? `${n.name.slice(0, 15)}…` : n.name}
                </text>
                <text x={10} y={35} fontSize={10} className="fill-ink-400">
                  {[
                    n.platform ? { web: "Web", h5: "H5", mp: "小程序", app: "App" }[n.platform] : "",
                    n.stats?.apiCount ? `接口 ${n.stats.apiCount}` : "",
                    n.stats?.tableCount ? `表 ${n.stats.tableCount}` : "",
                    n.owner || "",
                  ].filter(Boolean).join(" · ") || n.kindLabel}
                </text>
              </g>
            );
          }),
        )}
      </svg>
    </div>
  );
}
