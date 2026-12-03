import { useState } from "react";

/** 聚焦态浮动工具条：显示当前放大倍数、缩放控制、退出聚焦与收起。 */
export function FocusHintBar({
  zoom, onZoom, onExit,
}: {
  /** 当前缩放倍数（相对原始尺寸） */
  zoom: number;
  /** 缩放因子：>1 放大，<1 缩小 */
  onZoom: (factor: number) => void;
  onExit: () => void;
}) {
  const [collapsed, setCollapsed] = useState(false);
  if (collapsed) {
    return (
      <button
        className="absolute right-2 top-2 rounded bg-brand-600 px-2 py-1 text-[10px] text-white shadow hover:bg-brand-500"
        onClick={() => setCollapsed(false)}
        title="展开聚焦工具条"
      >
        聚焦中 · ×{zoom.toFixed(1)} ▾
      </button>
    );
  }
  const btn = "rounded bg-white/20 px-1.5 py-0.5 hover:bg-white/30";
  return (
    <div className="absolute right-2 top-2 flex items-center gap-1.5 rounded bg-brand-600 px-2.5 py-1.5 text-[10px] text-white shadow">
      <span>已聚焦 · 焦点 + 一跳邻居</span>
      <span className="rounded bg-white/20 px-1.5 py-0.5 font-mono" title="当前放大倍数">×{zoom.toFixed(1)}</span>
      <button className={btn} onClick={() => onZoom(1 / 1.2)} title="缩小">−</button>
      <button className={btn} onClick={() => onZoom(1.2)} title="放大">＋</button>
      <button className={btn} onClick={onExit}>退出 (Esc)</button>
      <button className={btn} onClick={() => setCollapsed(true)} title="收起工具条">收起 ▴</button>
    </div>
  );
}
