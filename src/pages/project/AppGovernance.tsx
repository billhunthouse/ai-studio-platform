import { useMemo, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppGovernance, AppHealSuggestion, AppRun } from "@/api/app-types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Select, Stat, Table, Tag } from "@/components/ui";

export function AppGovernance() {
  const { toast } = useApp();
  const data = useAsync(() => appAutoApi.governance(), [], null as AppGovernance | null);
  const runs = useAsync(() => appAutoApi.runs(), [], [] as AppRun[]);
  const [runId, setRunId] = useState("");
  const [stepIndex, setStepIndex] = useState("1");
  const [suggestion, setSuggestion] = useState<AppHealSuggestion | null>(null);
  const [busy, setBusy] = useState(false);

  const failedRuns = useMemo(() => runs.data.filter((r) => r.result === "失败"), [runs.data]);
  const runOptions = useMemo(() => ["选择失败执行", ...failedRuns.map((r) => `${r.id} · ${r.flow}`)], [failedRuns]);
  const selectedRun = failedRuns.find((r) => `${r.id} · ${r.flow}` === runId);
  const stepOptions = useMemo(() => ["1", ...(selectedRun?.steps ?? []).map((s) => String(s.index))], [selectedRun]);

  const heal = async () => {
    if (!selectedRun) { toast("请选择一条失败执行记录"); return; }
    setBusy(true);
    try {
      setSuggestion(await appAutoApi.heal({ runId: selectedRun.id, stepIndex: Number(stepIndex) }));
    } catch (e) { toast(e instanceof Error ? e.message : "获取建议失败"); }
    finally { setBusy(false); }
  };

  const baseline = async () => {
    if (!selectedRun) { toast("请选择一条执行记录"); return; }
    const step = selectedRun.steps?.find((s) => s.index === Number(stepIndex));
    try {
      await appAutoApi.saveBaseline({
        caseId: selectedRun.caseId || selectedRun.flow,
        title: selectedRun.flow, runId: selectedRun.id,
        stepIndex: Number(stepIndex), tolerance: 2,
      });
      toast(`已保存步骤 ${step?.index ?? stepIndex} 截图为视觉基线`);
      data.reload();
    } catch (e) { toast(e instanceof Error ? e.message : "保存基线失败"); }
  };

  const g = data.data;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-5 gap-3">
        <Stat label="自动化用例" value={g?.total.cases ?? "-"} />
        <Stat label="执行次数" value={g?.total.runs ?? "-"} />
        <Stat label="通过" value={g?.total.passed ?? "-"} />
        <Stat label="失败" value={g?.total.failed ?? "-"} />
        <Stat label="Flaky 隔离" value={g?.total.flaky ?? "-"} hint="不计入通过率" />
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card title="兼容矩阵（OS × 分辨率）">
          <Table cols={["等价类", "设备数", "执行", "通过", "失败", "覆盖"]}
            rows={(g?.matrix ?? []).map((cell) => [
              cell.label, cell.devices, cell.runs, cell.passed, cell.failed,
              <Tag key={cell.key} t={cell.covered ? "已覆盖" : "待覆盖"} dot={false} />,
            ])}
            loading={data.loading} empty="暂无设备与执行数据" />
          <div className="pt-3 text-[11px] leading-5 text-ink-500">
            · ROM / 语言 / 网络 / 包版本随每次执行写入适配快照，见执行记录详情。
            <br />· 设备池按等价类选最小集，避免堆设备但覆盖不变。
          </div>
        </Card>

        <Card title="失败归因与处理人">
          <Table cols={["分类", "次数", "建议处理人"]}
            rows={(g?.failures ?? []).map((f) => [f.category, f.count, f.owner])}
            loading={data.loading} empty="暂无失败记录" />
          <div className="pt-3 text-[11px] leading-5 text-ink-500">
            · 分类口径：产品缺陷 / 脚本问题 / 环境问题 / 设备问题；可人工复核改判。
            <br />· 自动化判定确定性、可复现，AI 只做解释不改判。
          </div>
        </Card>
      </div>

      <div className="grid grid-cols-2 gap-4">
        <Card title="Flaky 隔离">
          <Table cols={["用例", "翻转次数", "最近结果", "状态"]}
            rows={(g?.flaky ?? []).map((f) => [
              f.title || f.caseId, f.flips, f.lastResults.join(" → "),
              <Tag key={f.caseId} t={f.isolated ? "已隔离" : "观察中"} dot={false} />,
            ])}
            loading={data.loading} empty="暂无不稳定用例" />
        </Card>

        <Card title="视觉基线与自愈建议">
          <div className="space-y-2">
            <Field label="执行记录" hint="从失败记录中提取页面层级，给出替代定位候选">
              <Select className="w-full" opts={runOptions} value={runId} onChange={(e) => { setRunId(e.target.value); setSuggestion(null); }} />
            </Field>
            <div className="flex items-center gap-2">
              <Select opts={stepOptions} value={stepIndex} onChange={(e) => setStepIndex(e.target.value)} />
              <Btn v="secondary" loading={busy} onClick={() => void heal()}>获取自愈建议</Btn>
              <Btn v="ghost" onClick={() => void baseline()}>保存为基线</Btn>
            </div>
            {suggestion && (
              <div className="rounded-lg border border-line bg-ink-50/60 p-2 text-[11px]">
                <div className="mb-1 text-ink-600">{suggestion.reason}</div>
                {suggestion.candidates.length ? suggestion.candidates.map((c, i) => (
                  <div key={i} className="flex items-center gap-2 py-0.5 text-ink-600">
                    <Tag t={c.strategy} c="blue" dot={false} />
                    <span className="min-w-0 flex-1 truncate">{c.value}</span>
                    <span className="text-ink-400">{Math.round(c.confidence * 100)}%</span>
                  </div>
                )) : <Empty text="层级中未找到候选定位" />}
                <div className="pt-1 text-amber-600">候选仅作建议，需人工确认后应用；不会自动改写用例。</div>
              </div>
            )}
          </div>
        </Card>
      </div>

      <Card title="视觉基线库">
        <div className="flex flex-wrap gap-3">
          {(g?.baselines ?? []).length ? g!.baselines.map((b) => (
            <div key={b.id} className="w-32 overflow-hidden rounded-lg border border-line">
              {b.screenshotUrl ? <img src={b.screenshotUrl} alt={b.title} className="h-24 w-full object-cover" /> : <div className="h-24 bg-ink-100" />}
              <div className="px-2 py-1.5 text-[10px] text-ink-600">
                <div className="truncate font-medium" title={b.title}>{b.title}</div>
                <div className="truncate text-ink-400">{b.device} · {b.resolution || "-"}</div>
                <div className="mt-0.5 text-ink-400">容差 {b.tolerance}px · {b.createdAt}</div>
              </div>
            </div>
          )) : <Empty text="暂无视觉基线，可从上方执行记录保存" />}
        </div>
      </Card>
    </div>
  );
}
