import type { AppCase, AppRun } from "@/api/app-types";
import { Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { AppCaseRunHistory } from "./AppCaseRunHistory";

/** 用例详情抽屉：IR 步骤、Maestro 脚本，以及该用例的执行历史。 */
export function AppCaseDetailDrawer({ detail, runs, onClose, onOpenRun, onRerun, onViewAll, busy }: {
  detail: AppCase | null;
  runs: AppRun[];
  onClose: () => void;
  onOpenRun: (run: AppRun) => void;
  onRerun: (run: AppRun) => void;
  onViewAll: () => void;
  busy?: boolean;
}) {
  if (!detail) return null;
  return (
    <DetailDrawer open title={detail.title} onClose={onClose}
      fields={[
        { label: "用例 ID", value: detail.id },
        { label: "状态", value: detail.status },
        { label: "框架", value: detail.framework },
        { label: "安全扫描", value: detail.scan?.verdict || "-" },
        { label: "步骤数", value: detail.irSteps?.length ?? 0 },
      ]}>
      <div className="space-y-2">
        <div className="text-[11px] font-medium text-ink-600">App IR 步骤</div>
        {detail.irSteps?.map((s) => (
          <div key={s.index} className="flex flex-col gap-1 border-b border-line/60 py-1.5 last:border-0">
            <div className="flex items-center gap-2 text-[11px] text-ink-600">
              <span className="font-mono text-ink-400">{s.index}</span>
              <Tag t={s.keyword.replace(/^design_/, "")} c={s.keyword === "assert" ? "green" : "blue"} dot={false} />
              <span className="min-w-0 flex-1 break-words">{s.raw}</span>
              {s.confidence === "low" && <span className="shrink-0 text-rose-600">需核对</span>}
            </div>
            {s.keyword === "assert" && s.args?.expected && (
              <div className="pl-7 text-[10px] text-ink-500">断言：{String(s.args.expected)}</div>
            )}
          </div>
        ))}
        <div className="pt-2 text-[11px] font-medium text-ink-600">Maestro Flow 草稿（图像步骤需人工替换）</div>
        <pre className="max-h-80 overflow-auto rounded-lg bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
          {detail.script}
        </pre>
      </div>
      <AppCaseRunHistory item={detail} runs={runs} onOpenRun={onOpenRun} onRerun={onRerun} onViewAll={onViewAll} busy={busy} />
    </DetailDrawer>
  );
}
