import { useState } from "react";
import { testRunsApi } from "@/api/test-runs";
import type { TestRun } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Modal, Stat, Table, Tag } from "@/components/ui";

const STATUS: Record<string, { label: string; tone: "green" | "red" | "amber" | "gray" }> = {
  passed: { label: "通过", tone: "green" },
  failed: { label: "失败", tone: "red" },
  "env-issue": { label: "环境问题", tone: "amber" },
  timeout: { label: "超时", tone: "amber" },
  "no-tests": { label: "无用例", tone: "gray" },
};

const status = (value: string) => STATUS[value] ?? { label: value, tone: "gray" as const };
const pct = (value: number | undefined) => `${value ?? 0}%`;
const runnerLabel = (value?: string) => value === "maven" ? "Maven（Java）" : value === "pytest" ? "pytest（Python）" : "自动识别";

/** 单元测试运行记录：仓库级 pytest / Maven 真实执行历史与详情 */
export function UnitRuns() {
  const { toast } = useApp();
  const { data: runs, reload } = useAsync(
    () => testRunsApi.runs().catch(() => []),
    [],
    [] as Array<{ id: string; status: string; runner?: string; coveragePercent: number; finishedAt: string }>,
  );
  const [detail, setDetail] = useState<TestRun | null>(null);
  const [loading, setLoading] = useState(false);

  const openDetail = async (id: string) => {
    setLoading(true);
    try {
      setDetail(await testRunsApi.runDetail(id));
    } catch (e) {
      toast(e instanceof Error ? e.message : "加载运行详情失败");
    } finally {
      setLoading(false);
    }
  };

  const latest = runs[0];
  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="运行次数" value={runs.length} tip="口径：当前项目保留的仓库级单测运行记录数（最多 20 次）。" />
        <Stat label="最近状态" value={latest ? status(latest.status).label : "—"} tip="口径：最近一次仓库级单测执行结果。" />
        <Stat label="最近覆盖率" value={latest ? pct(latest.coveragePercent) : "—"} tip="口径：pytest-cov / JaCoCo 采集的真实行覆盖率，非静态估算。" />
        <Stat label="完成时间" value={latest?.finishedAt ?? "—"} tip="口径：最近一次运行完成时间。" />
      </div>

      <Card title="单测运行记录" extra={<span className="text-[10px] text-ink-400">点击进入详情 · 数据来自真实 pytest / Maven 执行</span>}>
        <Table
          cols={["记录", "状态", "运行器", "行覆盖率", "完成时间"]}
          empty="暂无单测运行记录，请先到「单元测试」页运行单测"
          rows={runs.map((r) => [
            <span key="id" className="font-mono text-[11px]">{r.id}</span>,
            <Tag key="s" t={status(r.status).label} c={status(r.status).tone} dot={false} />,
            <span key="r" className="text-[11px] text-ink-500">{runnerLabel(r.runner)}</span>,
            pct(r.coveragePercent),
            <span key="t" className="text-ink-500">{r.finishedAt}</span>,
          ])}
          onRowClick={(i) => void openDetail(runs[i].id)}
          actions={(i) => (
            <Btn v="secondary" size="sm" onClick={(e) => { e.stopPropagation(); void openDetail(runs[i].id); }}>详情</Btn>
          )}
        />
      </Card>

      <Modal open={!!detail} title={detail ? `${detail.id} · ${detail.repoName || "单测运行"}` : ""} onClose={() => setDetail(null)} width="max-w-4xl"
        footer={<Btn v="secondary" onClick={() => { setDetail(null); reload(); }}>关闭</Btn>}>
        {loading && <div className="text-xs text-ink-500">加载中…</div>}
        {detail && !loading && (
          <div className="space-y-4 text-xs">
            <div className="flex flex-wrap items-center gap-3">
              <Tag t={status(detail.status).label} c={status(detail.status).tone} dot={false} />
              <span>{runnerLabel(detail.runner)}</span>
              <span>通过 {detail.counts?.passed ?? 0} / 失败 {detail.counts?.failed ?? 0} / 错误 {detail.counts?.errors ?? 0} / 跳过 {detail.counts?.skipped ?? 0}</span>
              <span>行覆盖率 {pct(detail.coverage?.percent)}</span>
              <span>耗时 {detail.durationSeconds ?? 0}s</span>
              <span className="text-ink-500">{detail.finishedAt}</span>
            </div>

            {detail.envIssues?.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-amber-800">
                <div className="font-medium mb-1">环境问题</div>
                {detail.envIssues.map((issue) => <div key={issue}>{issue}</div>)}
              </div>
            )}

            {detail.coverage?.files?.length > 0 && (
              <div>
                <div className="mb-2 font-medium text-ink-700">覆盖率较低的文件</div>
                <Table
                  cols={["文件", "覆盖率", "语句数", "已覆盖"]}
                  rows={detail.coverage.files.slice(0, 10).map((f) => [
                    <span key="f" className="font-mono text-[11px] break-all">{f.file}</span>,
                    pct(f.percent),
                    String(f.statements),
                    String(f.covered),
                  ])}
                />
              </div>
            )}

            {(detail.failures?.length ?? 0) > 0 && (
              <div>
                <div className="mb-2 font-medium text-ink-700">失败 / 错误用例（{detail.failures?.length ?? 0}）</div>
                <div className="space-y-1">
                  {(detail.failures ?? []).slice(0, 20).map((f, i) => (
                    <div key={i} className="rounded border border-rose-200 bg-rose-50/60 p-2">
                      <div className="font-mono text-[11px] text-rose-800">{f.test} <span className="text-rose-500">· {f.kind}</span></div>
                      <div className="mt-0.5 line-clamp-3 text-[11px] text-ink-600" title={f.message}>{f.message || "（无错误详情）"}</div>
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div>
              <div className="mb-2 font-medium text-ink-700">单测输出尾部</div>
              <pre className="max-h-72 overflow-auto rounded-lg bg-ink-950 p-3 text-[11px] leading-relaxed text-ink-100">{detail.outputTail || "（无输出）"}</pre>
            </div>
          </div>
        )}
      </Modal>
    </div>
  );
}
