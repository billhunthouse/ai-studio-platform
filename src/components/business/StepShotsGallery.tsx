import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { Icon } from "@/components/ui";

export type GalleryShot = { index?: number; name: string; url: string };

/**
 * 步骤截图画廊：把全部截图平铺出来（张数与标签一致），点击任意一张放大，
 * 放大后支持左右翻页 / Esc 关闭。可选展示执行视频。
 */
export function StepShotsGallery({ shots, videoUrl, steps, emptyText = "本次执行没有截图" }: {
  shots: GalleryShot[];
  videoUrl?: string;
  steps?: Array<{ index?: number; raw: string }>;
  emptyText?: string;
}) {
  const [active, setActive] = useState<number | null>(null);

  useEffect(() => {
    if (active === null) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        // 捕获阶段拦截，避免同时触发外层 Modal 的 Esc 关闭
        e.stopPropagation();
        setActive(null);
      }
      if (e.key === "ArrowLeft") setActive((i) => (i === null ? null : Math.max(0, i - 1)));
      if (e.key === "ArrowRight") setActive((i) => (i === null ? null : Math.min(shots.length - 1, i + 1)));
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [active, shots.length]);

  const caption = (s: GalleryShot, i: number) => {
    const step = steps?.find((x) => x.index === s.index);
    return `步骤 ${s.index ?? i + 1}${step?.raw ? ` · ${step.raw}` : ""}`;
  };

  return (
    <div className="space-y-3">
      {shots.length > 0 ? (
        <>
          <div className="text-[11px] text-ink-500">共 {shots.length} 张截图 · 点击放大查看</div>
          <div className="grid grid-cols-2 gap-2 md:grid-cols-3">
            {shots.map((s, i) => (
              <button key={`${s.url}-${i}`} type="button" onClick={() => setActive(i)}
                className="group overflow-hidden rounded-lg border border-line text-left transition hover:border-brand-400">
                <img src={s.url} alt={`步骤 ${s.index ?? i + 1}`} loading="lazy"
                  className="aspect-video w-full bg-ink-50 object-cover object-top transition group-hover:opacity-90" />
                <div className="truncate px-2 py-1 text-[10px] text-ink-500">{caption(s, i)}</div>
              </button>
            ))}
          </div>
        </>
      ) : (
        <div className="py-6 text-center text-xs text-ink-400">{emptyText}</div>
      )}
      {videoUrl && <video src={videoUrl} controls preload="metadata"
        className="mx-auto block max-h-[360px] w-auto max-w-full rounded-lg border border-line bg-ink-950 object-contain" />}

      {active !== null && shots[active] && createPortal(
        <div className="fixed inset-0 z-[60] flex flex-col items-center justify-center bg-ink-950/85 p-6" onClick={() => setActive(null)}>
          <div className="flex w-full max-w-6xl items-center justify-between pb-2 text-[12px] text-white" onClick={(e) => e.stopPropagation()}>
            <span className="truncate pr-4">{caption(shots[active], active)} · {active + 1}/{shots.length}</span>
            <button type="button" onClick={() => setActive(null)} aria-label="关闭"
              className="grid h-8 w-8 shrink-0 place-items-center rounded-lg text-white hover:bg-white/15">
              <Icon name="close" size={18} />
            </button>
          </div>
          <img src={shots[active].url} alt={caption(shots[active], active)}
            className="max-h-[78vh] max-w-full rounded-lg border border-white/20 object-contain" onClick={(e) => e.stopPropagation()} />
          <div className="flex items-center gap-3 pt-3 text-[12px] text-white" onClick={(e) => e.stopPropagation()}>
            <button type="button" disabled={active === 0} onClick={() => setActive((i) => Math.max(0, (i ?? 0) - 1))}
              className="rounded-lg border border-white/30 px-3 py-1.5 disabled:opacity-40 hover:bg-white/10">← 上一张</button>
            <span>{active + 1} / {shots.length}</span>
            <button type="button" disabled={active === shots.length - 1} onClick={() => setActive((i) => Math.min(shots.length - 1, (i ?? 0) + 1))}
              className="rounded-lg border border-white/30 px-3 py-1.5 disabled:opacity-40 hover:bg-white/10">下一张 →</button>
          </div>
        </div>,
        document.body,
      )}
    </div>
  );
}
