import type { AppCase, AppRun } from "@/api/app-types";
import { Btn, Empty, Tag } from "@/components/ui";
import { displayDuration, resultTone, runsOfCase } from "./runUtils";

const MAX_SHOWN = 5;

/** 用例详情抽屉内的「执行历史」分区：按 caseId 关联，可直接看证据或重跑。 */
export function AppCaseRunHistory({ item, runs, onOpenRun, onRerun, onViewAll, busy }: {
  item: AppCase;
  runs: AppRun[];
  onOpenRun: (run: AppRun) => void;
  onRerun: (run: AppRun) => void;
  onViewAll: () => void;
  busy?: boolean;
}) {
  const related = runsOfCase(runs, item);
  const shown = related.slice(0, MAX_SHOWN);

  return (
    <div className="mt-3 border-t border-ink-100 pt-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-[11px] font-medium text-ink-600">执行历史（{related.length}）</span>
        <button className="text-[11px] text-brand-600 hover:underline" onClick={onViewAll}>在下方看全部历史</button>
      </div>
      {shown.length ? (
        <div className="space-y-1.5">
          {shown.map((r) => (
            <div key={r.id} className="flex items-center gap-2 rounded-lg border border-line px-2.5 py-2">
              <Tag t={r.result} c={resultTone(r.result)} dot={false} />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[11px] text-ink-700">{r.flow}</div>
                <div className="font-mono text-[10px] text-ink-400">{r.id} · {r.device} · {r.time || "—"} · {displayDuration(r.duration)}</div>
              </div>
              <span className="shrink-0 text-[10px] text-ink-500">
                {r.evidence?.screenshots?.length ? `${r.evidence.screenshots.length} 张` : "无截图"}
              </span>
              <Btn v="text" size="sm" onClick={() => onOpenRun(r)}>证据</Btn>
              <Btn v="text" size="sm" loading={busy} onClick={() => void onRerun(r)}>重跑</Btn>
            </div>
          ))}
          {related.length > MAX_SHOWN && (
            <button className="w-full pt-1 text-center text-[11px] text-brand-600 hover:underline" onClick={onViewAll}>
              还有 {related.length - MAX_SHOWN} 条，在下方查看全部历史
            </button>
          )}
        </div>
      ) : (
        <Empty text="该用例还没有执行记录；确认用例后可在上方点「执行」跑一条" />
      )}
    </div>
  );
}
