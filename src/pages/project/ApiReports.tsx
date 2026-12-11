import { useMemo, useState } from "react";
import { apiTestApi, defectsApi } from "@/api";
import type { ApiExecution } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Input, Select, Stat, Table, Tag, Toolbar } from "@/components/ui";
import { ExecutionDetailDrawer } from "./api/ExecutionDetailDrawer";

const TYPES = ["全部类型", "单用例", "场景", "套件"];
const STATUSES = ["全部状态", "通过", "失败", "错误", "已停止", "执行中", "待执行"];
const TRIGGERS = ["全部触发", "手动", "计划任务", "API 调用", "Jenkins", "CI/CD"];
const STATUS_TONE: Record<string, "green" | "red" | "amber" | "gray" | "blue"> = {
  通过: "green", 失败: "red", 错误: "red", 已停止: "gray", 执行中: "blue", 待执行: "amber",
};

export function ApiReports() {
  const [executionType, setExecutionType] = useState("全部类型");
  const [status, setStatus] = useState("全部状态");
  const [trigger, setTrigger] = useState("全部触发");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const { data, reload } = useAsync(() => apiTestApi.reports({
    executionType: executionType === "全部类型" ? undefined : executionType,
    status: status === "全部状态" ? undefined : status,
    trigger: trigger === "全部触发" ? undefined : trigger,
    from: from || undefined, to: to || undefined,
  }), [executionType, status, trigger, from, to], [] as ApiExecution[]);
  const { toast } = useApp();
  const [detail, setDetail] = useState<ApiExecution | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [checked, setChecked] = useState<Set<string>>(new Set());

  const sorted = useMemo(
    () => [...data].sort((a, b) => String(b.startedAt ?? b.createdAt ?? "").localeCompare(String(a.startedAt ?? a.createdAt ?? ""))),
    [data],
  );
  const success = data.filter((item) => (item.status ?? (item.result === "成功" ? "通过" : "失败")) === "通过").length;
  const failed = data.filter((item) => (item.status ?? "") === "失败" || (item.status ?? "") === "错误").length;
  const rate = data.length > 0 ? Math.round((success / data.length) * 100) : 0;

  const toggle = (id: string) => {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id); else next.add(id);
    setChecked(next);
  };

  const fileDraft = async (report: ApiExecution, caseName: string, error: string) => {
    try {
      await defectsApi.createDraft({ title: `${caseName} 执行失败`, detail: error, caseId: "" });
      toast("已生成缺陷草稿，请到「缺陷管理 → 待确认草稿」确认");
    } catch (err) {
      toast(err instanceof Error ? err.message : "提单失败");
    }
  };

  const retriage = async (report: ApiExecution, index: number, triage: string) => {
    try {
      const updated = await apiTestApi.retriage(report.id, index, triage);
      setDetail((current) => (current && current.id === report.id
        ? { ...current, failures: updated.failures, details: updated.details ?? current.details } : current));
      toast(`已改判为「${triage}」`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "改判失败");
    }
  };

  const runAnalysis = async (reportId: string, refresh = false) => {
    setAnalyzing(true);
    try {
      const analysis = await apiTestApi.aiAnalysis(reportId, refresh);
      setDetail((current) => (current && current.id === reportId ? { ...current, aiAnalysis: analysis } : current));
      if (analysis.status === "unavailable") toast(`归因分析暂不可用：${analysis.reason}`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "归因分析失败");
    } finally {
      setAnalyzing(false);
    }
  };

  const batchRemove = async () => {
    if (checked.size === 0 || !window.confirm(`确定删除选中的 ${checked.size} 条执行记录？`)) return;
    try {
      const result = await apiTestApi.batchDeleteReports(Array.from(checked));
      toast(`已删除 ${result.deleted} 条执行记录`);
      setChecked(new Set());
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "批量删除失败");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="总执行次数" value={data.length} tip="口径：当前筛选条件下的执行记录总数（单用例/场景/套件每次执行各一条）。" />
        <Stat label="成功次数" value={success} tip="口径：状态为「通过」的执行记录数。" />
        <Stat label="失败次数" value={failed} tip="口径：状态为「失败」或「错误」的执行记录数。" />
        <Stat label="成功率" value={`${rate}%`} tip="口径：成功次数 ÷ 总执行次数。" />
      </div>

      <Card>
        <Toolbar placeholder="搜索执行对象" filters={<span />}>
          <Select opts={TYPES} value={executionType} onChange={(e) => setExecutionType(e.target.value)} />
          <Select opts={STATUSES} value={status} onChange={(e) => setStatus(e.target.value)} />
          <Select opts={TRIGGERS} value={trigger} onChange={(e) => setTrigger(e.target.value)} />
          <Input type="date" className="h-9 w-36 text-[11px]" value={from} onChange={(e) => setFrom(e.target.value)} aria-label="开始日期" />
          <span className="text-[10px] text-ink-400">至</span>
          <Input type="date" className="h-9 w-36 text-[11px]" value={to} onChange={(e) => setTo(e.target.value)} aria-label="结束日期" />
          {checked.size > 0 && <Btn v="danger" size="sm" onClick={() => void batchRemove()}>批量删除（{checked.size}）</Btn>}
        </Toolbar>
        <Table
          cols={["", "记录", "类型", "状态", "触发方式", "通过/总数", "耗时", "开始时间"]}
          rows={sorted.map((report) => [
            <input key="pick" type="checkbox" aria-label={`选择 ${report.name}`}
              checked={checked.has(report.id)} onChange={() => toggle(report.id)} />,
            <span key="name" className="block max-w-64 truncate font-medium text-ink-800" title={report.name}>{report.name}</span>,
            <Tag key="type" t={report.executionType ?? "套件"} c="gray" dot={false} />,
            <Tag key="status" t={report.status ?? report.result} c={STATUS_TONE[report.status ?? ""] ?? "gray"} dot={false} />,
            <span key="trigger" className="text-[11px] text-ink-500">{report.trigger ?? "手动"}</span>,
            <span key="pass" className="tabular-nums">{report.passed}/{report.total}</span>,
            <span key="duration">{report.duration}</span>,
            <span key="start" className="text-[11px] text-ink-500">{report.startedAt ?? report.createdAt ?? report.time}</span>,
          ])}
          actions={(index) => (
            <>
              <Btn v="ghost" size="sm" onClick={() => setDetail(sorted[index])}>查看</Btn>
              <Btn v="ghost" size="sm" onClick={() => {
                downloadText(`${sorted[index].name}.json`, JSON.stringify(sorted[index], null, 2), "application/json");
                toast("报告已导出");
              }}>导出</Btn>
            </>
          )}
        />
      </Card>

      <ExecutionDetailDrawer
        report={detail} open={!!detail} onClose={() => setDetail(null)}
        analyzing={analyzing} onAnalyze={(id, refresh) => void runAnalysis(id, refresh)}
        onRetriage={(report, index, triage) => void retriage(report, index, triage)}
        onFileDraft={(report, caseName, error) => void fileDraft(report, caseName, error)}
      />
    </div>
  );
}
