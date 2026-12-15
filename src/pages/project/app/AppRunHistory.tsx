import { useMemo, useState } from "react";
import type { AppCase, AppRun } from "@/api/app-types";
import { useApp } from "@/store/app";
import { Btn, Card, Select, Stat, Table, Tag, Toolbar } from "@/components/ui";
import { AppRunError } from "./AppRunDetailDrawer";
import { KIND_OPTIONS, RESULT_OPTIONS, displayDuration, resultTone, runStats, runsOfCase } from "./runUtils";

/** 页面下方的全量执行记录区；focusCase 非空时联动只显示该用例的历史。 */
export function AppRunHistory({ runs, loading, error, reload, focusCase, onClearFocus, onOpenRun, onRerun, onLive, onRegression, regressionHint, busy }: {
  runs: AppRun[];
  loading: boolean;
  error?: string | null;
  reload: () => void;
  focusCase: AppCase | null;
  onClearFocus: () => void;
  onOpenRun: (run: AppRun) => void;
  onRerun: (run: AppRun) => void;
  onLive: (runId: string) => void;
  /** 全量回归：把当前列表里所有可重跑的执行记录重新提交真机执行 */
  onRegression?: () => void;
  /** 回归按钮不可用时的原因（如未选设备），用于 title 提示而不是静默禁用 */
  regressionHint?: string;
  busy?: boolean;
}) {
  const { toast } = useApp();
  const [keyword, setKeyword] = useState("");
  const [result, setResult] = useState(RESULT_OPTIONS[0]);
  const [kind, setKind] = useState(KIND_OPTIONS[0]);

  const scoped = useMemo(() => runsOfCase(runs, focusCase), [runs, focusCase]);
  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return scoped.filter((r) => {
      const hit = !q || [r.flow, r.device, r.id, r.operator].some((v) => (v ?? "").toLowerCase().includes(q));
      const hitResult = result === "全部结果" || r.result === result;
      const hitKind = kind === "全部类型" || (r.kind ?? "单条") === kind;
      return hit && hitResult && hitKind;
    });
  }, [scoped, keyword, result, kind]);
  const stats = useMemo(() => runStats(scoped), [scoped]);

  if (error) return <AppRunError message={error} onRetry={reload} />;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="执行总数" value={stats.total} hint={`单条 ${stats.single} · 批次 ${stats.batch}`} />
        <Stat label="通过率" value={stats.passRate} hint={`成功 ${stats.passed} 次`} />
        <Stat label="失败" value={stats.failed} hint="按失败分类归因" />
        <Stat label="平均耗时" value={stats.avg} hint={`基于 ${stats.timedCount} 条有效耗时`} />
      </div>

      <Card
        title="App 执行记录"
        extra={
          <div className="flex items-center gap-2">
            {focusCase && (
              <span className="text-[11px] text-ink-500">
                仅显示「{focusCase.title}」· {scoped.length} 条
                <button className="ml-1.5 text-brand-600 hover:underline" onClick={onClearFocus}>查看全部</button>
              </span>
            )}
            <Btn
              v="ghost"
              loading={busy}
              disabled={!onRegression}
              title={regressionHint || "把当前列表里的执行记录重新提交到真机跑一遍"}
              onClick={() => (onRegression ? void onRegression() : toast("请先在用例库选择在线空闲设备"))}
            >
              触发回归
            </Btn>
          </div>
        }
        className="[&>div]:p-4"
      >
        {!focusCase && (
          <div className="mb-3 rounded-lg border border-brand-100 bg-brand-50/60 px-3 py-2 text-[11px] leading-5 text-ink-600">
            点击上方任一用例的「详情」，可在此联动查看该用例的历史执行；当前为全量记录。
          </div>
        )}
        <Toolbar
          placeholder="搜索流程 / 设备 / 执行人"
          onSearch={setKeyword}
          filters={
            <>
              <Select opts={RESULT_OPTIONS} value={result} onChange={(e) => setResult(e.target.value)} aria-label="结果筛选" />
              <Select opts={KIND_OPTIONS} value={kind} onChange={(e) => setKind(e.target.value)} aria-label="类型筛选" />
            </>
          }
        />
        <Table
          cols={["流程", "类型", "设备", "结果", "通过率", "执行时间", "耗时", "证据"]}
          rows={filtered.map((r) => [
            <span key="flow" className="flex flex-col">
              <span className="truncate text-ink-800">{r.flow}</span>
              <span className="font-mono text-[10px] text-ink-400">{r.id}{r.operator ? ` · ${r.operator}` : ""}</span>
            </span>,
            <Tag key="kind" t={r.kind ?? "单条"} c={(r.kind ?? "单条") === "批次" ? "blue" : "gray"} dot={false} />,
            r.device,
            <Tag key="result" t={r.result} c={resultTone(r.result)} />,
            r.passRate ?? "—",
            r.time || "—",
            displayDuration(r.duration),
            r.evidence?.screenshots?.length ? `${r.evidence.screenshots.length} 张` : "—",
          ])}
          loading={loading}
          empty={focusCase ? "该用例还没有执行记录，可先在上方执行" : "还没有执行记录，去「UI Flow 编排」跑一条试运行"}
          onRowClick={(i) => onOpenRun(filtered[i])}
          actions={(i) => (
            <>
              <Btn v="ghost" size="sm" onClick={() => onOpenRun(filtered[i])}>详情</Btn>
              {(filtered[i].status === "执行中" || filtered[i].status === "排队中") && (
                <Btn v="secondary" size="sm" onClick={() => onLive(filtered[i].id)}>实时</Btn>
              )}
              <Btn v="ghost" size="sm" loading={busy} onClick={() => void onRerun(filtered[i])}>重跑</Btn>
            </>
          )}
        />
      </Card>
    </div>
  );
}
