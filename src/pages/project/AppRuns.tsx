import { useCallback, useMemo, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppRun } from "@/api/app-types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Empty, Select, Stat, Table, Tag, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { AppRunLive } from "./app/AppRunLive";

const RESULT_OPTIONS = ["全部结果", "成功", "失败"];
const KIND_OPTIONS = ["全部类型", "单条", "批次"];

const resultTone = (v: string): "green" | "red" | "amber" => (v === "成功" ? "green" : v === "失败" ? "red" : "amber");
const toSeconds = (v: string) => {
  const m = v.match(/(?:(\d+)m)?(\d+)s/);
  return m ? Number(m[1] ?? 0) * 60 + Number(m[2] ?? 0) : 0;
};
const formatSeconds = (s: number) => (s >= 60 ? `${Math.floor(s / 60)}m${s % 60}s` : `${s}s`);

function Evidence({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded-lg border border-line bg-ink-50/60 p-3">
      <div className="text-[11px] text-ink-500">{label}</div>
      <div className="mt-1 text-xs font-medium text-ink-800">{value}</div>
      {hint && <div className="mt-1 truncate text-[10px] text-ink-500">{hint}</div>}
    </div>
  );
}

export function AppRuns() {
  const { data, loading, error, reload } = useAsync(() => appAutoApi.runs(), [], [] as AppRun[]);
  const [detail, setDetail] = useState<AppRun | null>(null);
  const [keyword, setKeyword] = useState("");
  const [result, setResult] = useState(RESULT_OPTIONS[0]);
  const [kind, setKind] = useState(KIND_OPTIONS[0]);
  const [liveId, setLiveId] = useState("");
  const [busy, setBusy] = useState(false);
  const { addTask, toast } = useApp();
  const handleLiveDone = useCallback(() => { reload(); setLiveId(""); }, [reload]);

  const filtered = useMemo(() => {
    const q = keyword.trim().toLowerCase();
    return data.filter((r) => {
      const hit = !q || [r.flow, r.device, r.id, r.operator].some((v) => (v ?? "").toLowerCase().includes(q));
      const hitResult = result === "全部结果" || r.result === result;
      const hitKind = kind === "全部类型" || (r.kind ?? "单条") === kind;
      return hit && hitResult && hitKind;
    });
  }, [data, keyword, result, kind]);

  const stats = useMemo(() => {
    const passed = data.filter((r) => r.result === "成功").length;
    const failed = data.filter((r) => r.result === "失败").length;
    const total = data.reduce((s, r) => s + toSeconds(r.duration), 0);
    return {
      total: data.length,
      passed,
      failed,
      passRate: data.length ? `${Math.round((passed / data.length) * 100)}%` : "—",
      avg: data.length ? formatSeconds(Math.round(total / data.length)) : "—",
    };
  }, [data]);

  /** 阶段 D：只重跑失败步骤，不做全量重跑；有 caseId 时保留用例上下文。 */
  const rerun = async (run: AppRun) => {
    const failed = (run.steps ?? []).filter((s) => s.status === "失败").map((s) => s.index);
    const subset = failed.length ? (run.irSteps ?? []).filter((s) => failed.includes(s.index)) : run.irSteps ?? [];
    if (!run.deviceId || !subset.length) {
      await addTask(`App 重跑 · ${run.flow}`, "App", () => appAutoApi.execute(run.flow, run.device));
      toast("已提交兼容重跑（历史记录缺少步骤参数，走旧执行入口）");
      return;
    }
    setBusy(true);
    try {
      const result = await appAutoApi.startRun({
        caseId: run.caseId, flow: run.flow, deviceId: run.deviceId, irSteps: subset,
      });
      setLiveId(result.run.id);
      toast(`已提交失败步骤重跑（${failed.length} 步），可在实时视图查看`);
    } catch (e) { toast(e instanceof Error ? e.message : "重跑失败"); }
    finally { setBusy(false); }
  };

  if (error) {
    return (
      <Card title="执行记录">
        <Empty text={`执行记录加载失败：${error}`} action={<Btn onClick={reload}>重试</Btn>} />
      </Card>
    );
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="执行总数" value={stats.total} hint={`单条 ${data.filter((r) => (r.kind ?? "单条") === "单条").length} · 批次 ${data.filter((r) => r.kind === "批次").length}`} />
        <Stat label="通过率" value={stats.passRate} hint={`成功 ${stats.passed} 次`} />
        <Stat label="失败" value={stats.failed} hint="按失败分类归因" />
        <Stat label="平均耗时" value={stats.avg} hint="含排队与步骤执行" />
      </div>

      {liveId && <Card title="实时执行进度"><AppRunLive runId={liveId} onDone={handleLiveDone} /></Card>}

      <Card
        title="App 执行记录"
        extra={<Btn v="ghost" onClick={() => toast("全量回归执行器尚未接入，请在 UI 自动化模块执行用例")}>触发回归</Btn>}
        className="[&>div]:p-4"
      >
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
            r.time,
            r.duration,
            r.evidence?.screenshots?.length ? `${r.evidence.screenshots.length} 张` : "—",
          ])}
          loading={loading}
          empty="还没有执行记录，去「UI Flow 编排」跑一条试运行"
          onRowClick={(i) => setDetail(filtered[i])}
          actions={(i) => (
            <>
              <Btn v="ghost" size="sm" onClick={() => setDetail(filtered[i])}>详情</Btn>
              {(filtered[i].status === "执行中" || filtered[i].status === "排队中") && (
                <Btn v="secondary" size="sm" onClick={() => setLiveId(filtered[i].id)}>实时</Btn>
              )}
              <Btn v="ghost" size="sm" loading={busy} onClick={() => void rerun(filtered[i])}>重跑</Btn>
            </>
          )}
        />
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `执行详情 · ${detail.flow}` : ""}
        onClose={() => setDetail(null)}
        width="max-w-2xl"
        fields={detail ? [
          { label: "设备", value: detail.device },
          { label: "结果", value: <Tag t={detail.result} c={resultTone(detail.result)} /> },
          { label: "类型", value: detail.kind ?? "单条" },
          { label: "用例数", value: detail.caseCount ?? 1 },
          { label: "通过率", value: detail.passRate ?? "—" },
          { label: "执行人", value: detail.operator ?? "—" },
          { label: "失败分类", value: detail.failureCategory ?? "-" },
          { label: "执行适配器", value: detail.evidence?.adapter ?? "-" },
          { label: "适配快照", value: detail.evidence?.compatibility ? `${detail.evidence.compatibility.os} · ${detail.evidence.compatibility.resolution} · ${detail.evidence.compatibility.network}` : "-" },
          { label: "执行时间", value: detail.time },
          { label: "耗时", value: detail.duration },
        ] : []}
        footer={
          <div className="flex flex-wrap gap-2">
            <Btn v="ghost" onClick={() => { if (detail) { downloadText(`${detail.id}.json`, JSON.stringify(detail, null, 2), "application/json"); toast("完整证据包已导出"); } }}>导出证据包</Btn>
            <Btn v="ghost" onClick={() => toast("缺陷草稿已创建，请到「任务与报告 → 缺陷管理」完善")}>生成缺陷</Btn>
            <Btn onClick={() => { if (detail) void rerun(detail); }}>重跑失败步骤</Btn>
          </div>
        }
      >
        {detail && (
          <div className="space-y-5 text-xs">
            <div>
              <div className="mb-2 flex items-center justify-between">
                <span className="text-ink-500">执行步骤</span>
                <span className="text-[10px] text-ink-400">{detail.steps?.length ?? 0} 步 · 按序留存</span>
              </div>
              {detail.steps?.length ? (
                <div className="overflow-hidden rounded-lg border border-line">
                  {detail.steps.map((s) => (
                    <div key={s.index} className="border-b border-line/60 px-2.5 py-2 last:border-0">
                      <div className="flex items-center gap-2">
                        <span className="w-5 font-mono text-ink-400">{s.index}</span>
                        <span className="min-w-0 flex-1 truncate text-ink-700">{s.name}</span>
                        <span className="font-mono text-[10px] text-ink-400">{s.duration}</span>
                        <Tag t={s.status} c={s.status === "通过" ? "green" : s.status === "失败" ? "red" : "gray"} />
                      </div>
                      {(s.locator || s.assertion) && <div className="mt-1 pl-7 font-mono text-[10px] text-ink-500">{s.locator ?? s.assertion}</div>}
                      {s.note && <div className="mt-1 pl-7 text-[11px] text-amber-700">{s.note}</div>}
                      {(s.screenshotUrl || s.hierarchyUrl || s.logUrl || s.traceUrl) && (
                        <div className="mt-1 flex gap-2 pl-7 text-[10px] text-brand-600">
                          {s.screenshotUrl && <a href={s.screenshotUrl} target="_blank" rel="noreferrer">截图</a>}
                          {s.hierarchyUrl && <a href={s.hierarchyUrl} target="_blank" rel="noreferrer">层级</a>}
                          {s.logUrl && <a href={s.logUrl} target="_blank" rel="noreferrer">日志</a>}
                          {s.traceUrl && <a href={s.traceUrl} target="_blank" rel="noreferrer">Trace</a>}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <Empty text="历史记录未留存步骤明细" />
              )}
            </div>

            <div>
              <div className="mb-2 text-ink-500">失败现场五件套</div>
              <div className="grid grid-cols-2 gap-2">
                <Evidence label="截图" value={`${detail.evidence?.screenshots?.length ?? 0} 张`} hint="每步全量留存，点击步骤可查看" />
                <Evidence label="视频" value={detail.evidence?.videoUrl ? "已留存" : "无"} hint={detail.evidence?.note} />
                <Evidence label="页面层级 dump" value={`${detail.evidence?.hierarchy?.length ?? 0} 份`} />
                <Evidence label="设备日志" value={detail.evidence?.deviceLog ? "已留存" : "无"} />
                <Evidence label="接口 trace" value={detail.evidence?.trace ? "已留存" : "无"} />
              </div>
              {!!detail.evidence?.screenshots?.length && (
                <div className="mt-2 grid grid-cols-4 gap-2">
                  {detail.evidence.screenshots.map((s, i) => (
                    <div key={i} className="overflow-hidden rounded-lg border border-line">
                      <img src={s} alt={`步骤 ${i + 1} 截图`} className="h-16 w-full object-cover" />
                      <div className="px-1 py-0.5 text-center text-[10px] text-ink-500">步骤 {i + 1}</div>
                    </div>
                  ))}
                </div>
              )}
              {detail.evidence?.videoUrl && (
                <video controls src={detail.evidence.videoUrl} className="mt-2 h-40 w-full rounded-lg border border-line bg-black" />
              )}
              {(detail.evidence?.hierarchy || detail.evidence?.deviceLog || detail.evidence?.trace) && (
                <pre className="mt-2 max-h-40 overflow-auto rounded-lg border border-line bg-ink-950 p-3 font-mono text-[10px] leading-5 text-ink-100">
                  {[detail.evidence?.hierarchy, detail.evidence?.deviceLog, detail.evidence?.trace].filter(Boolean).join("\n")}
                </pre>
              )}
            </div>
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}
