import { useEffect, useRef, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppRunEvent, AppRunStep } from "@/api/app-types";
import { Tag } from "@/components/ui";

/** 执行中的 SSE 实时视图：步骤日志、进度与逐步截图，执行结束后回调刷新列表。 */
export function AppRunLive({ runId, onDone }: { runId: string; onDone?: () => void }) {
  const [events, setEvents] = useState<AppRunEvent[]>([]);
  const [steps, setSteps] = useState<AppRunStep[]>([]);
  const [progress, setProgress] = useState(0);
  const doneRef = useRef(false);

  useEffect(() => {
    setEvents([]);
    setSteps([]);
    setProgress(0);
    doneRef.current = false;
    const stop = appAutoApi.subscribe(runId, (event) => {
      if (event.type === "heartbeat") return;
      setEvents((prev) => [...prev.slice(-60), event]);
      if (typeof event.progress === "number") setProgress(event.progress);
      if (event.step) setSteps((prev) => [...prev.filter((s) => s.index !== event.step!.index), event.step!]);
      if ((event.type === "done" || event.type === "error") && !doneRef.current) {
        doneRef.current = true;
        onDone?.();
      }
    });
    return stop;
  }, [runId, onDone]);

  if (!runId) return null;
  return (
    <div className="space-y-2 rounded-lg border border-line bg-ink-50/50 p-3">
      <div className="flex items-center justify-between text-[11px]">
        <span className="font-medium text-ink-700">实时执行 · {runId}</span>
        <span className="text-ink-500">进度 {progress}%</span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-ink-200">
        <div className="h-full rounded-full bg-brand-500 transition-all" style={{ width: `${progress}%` }} />
      </div>
      <div className="max-h-44 space-y-1 overflow-auto">
        {events.map((event, i) => (
          <div key={`${event.at}-${i}`} className="flex items-center gap-2 text-[11px] text-ink-600">
            <span className="font-mono text-ink-400">{event.at}</span>
            <Tag t={event.type === "done" ? "完成" : event.type === "error" ? "失败" : event.type} dot={false} />
            <span className="min-w-0 flex-1 truncate">{event.message}</span>
          </div>
        ))}
      </div>
      {steps.length > 0 && (
        <div className="flex gap-2 overflow-x-auto pt-1">
          {steps.map((step) => (
            <div key={step.index} className="w-20 shrink-0 text-center">
              {step.screenshotUrl ? (
                <img src={step.screenshotUrl} alt={`步骤 ${step.index}`} className="h-14 w-full rounded border border-line object-cover" />
              ) : <div className="h-14 w-full rounded bg-ink-100" />}
              <div className="truncate text-[10px] text-ink-500" title={step.name}>{step.index}. {step.status}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
