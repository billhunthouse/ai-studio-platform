interface Point {
  file: string;
  churn: number;
  fanIn: number;
}

/**
 * 改动×依赖象限（轻量 SVG，无图表库）：横轴改动次数，纵轴跨文件被调用次数。
 * 右上角 = 常改且被依赖多，回归优先照顾。
 */
export function QuadrantChart({ points }: { points: Point[] }) {
  const width = 520;
  const height = 280;
  const pad = 36;
  const maxChurn = Math.max(1, ...points.map((p) => p.churn));
  const maxFan = Math.max(1, ...points.map((p) => p.fanIn));
  const x = (value: number) => pad + (value / maxChurn) * (width - pad * 2);
  const y = (value: number) => height - pad - (value / maxFan) * (height - pad * 2);

  return (
    <div className="rounded-lg border border-ink-100 p-2">
      <svg viewBox={`0 0 ${width} ${height}`} className="h-64 w-full">
        <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="#cbd5e1" />
        <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="#cbd5e1" />
        <text x={width / 2} y={height - 8} textAnchor="middle" fontSize="10" fill="#64748b">改动次数（最近提交）</text>
        <text x={12} y={pad - 10} fontSize="10" fill="#64748b">被调用次数</text>
        {points.map((p) => (
          <g key={p.file}>
            <circle cx={x(p.churn)} cy={y(p.fanIn)} r={5} fill="#6366f1" fillOpacity="0.7">
              <title>{`${p.file}\n改动 ${p.churn} 次 · 被调用 ${p.fanIn} 次`}</title>
            </circle>
          </g>
        ))}
        <text x={width - pad} y={height - pad - 6} textAnchor="end" fontSize="9" fill="#94a3b8">常改且被依赖 → 优先回归</text>
      </svg>
    </div>
  );
}