import { useMemo, useState } from "react";
import { apiTestApi, tasksApi, testcasesApi } from "@/api";
import type { ApiExecution, ApiScenario, ApiSuite, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Input, Table, Tag, Toolbar } from "@/components/ui";
import { SuiteEditModal } from "./api/SuiteEditModal";
import { SuiteRunModal, type SuiteRunOptions } from "./api/SuiteRunModal";
import { SuiteCasesModal } from "./api/SuiteCasesModal";
import { ExecutionDetailDrawer } from "./api/ExecutionDetailDrawer";
import { ExecutionHistoryModal } from "./api/ExecutionHistoryModal";

const STATUS_TONE: Record<string, "green" | "amber" | "gray"> = { 启用: "green", 停用: "amber", 已归档: "gray" };

export function ApiSuites() {
  const { data, setData, reload } = useAsync(() => apiTestApi.suites(), [], [] as ApiSuite[]);
  const { data: cases } = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: scenarios } = useAsync(() => apiTestApi.scenarios().catch(() => []), [], [] as ApiScenario[]);
  const { setDockOpen, toast } = useApp();
  const [query, setQuery] = useState("");
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [running, setRunning] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [editSuite, setEditSuite] = useState<ApiSuite | null>(null);
  const [runSuite, setRunSuite] = useState<ApiSuite | null>(null);
  const [casesSuite, setCasesSuite] = useState<ApiSuite | null>(null);
  const [historySuiteId, setHistorySuiteId] = useState("");
  const [historyReport, setHistoryReport] = useState<ApiExecution | null>(null);

  const apiCases = cases.filter((item) => (item.caseType ?? (item.relatedApi ? "api" : "functional")) === "api");
  const list = useMemo(() => {
    const keyword = query.trim().toLowerCase();
    if (!keyword) return data;
    return data.filter((item) => item.name.toLowerCase().includes(keyword)
      || (item.tags ?? []).some((tag) => tag.toLowerCase().includes(keyword)));
  }, [data, query]);

  const toggle = (id: string) => {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id); else next.add(id);
    setChecked(next);
  };

  const run = async (suite: ApiSuite, options: SuiteRunOptions) => {
    setRunSuite(null);
    setRunning(suite.id);
    setDockOpen(true);
    try {
      const task = await apiTestApi.runSuite(suite.id, options);
      const final = await tasksApi.waitDone(task.id);
      toast(final.status === "已完成" ? `套件「${suite.name}」执行完成：${final.result ?? ""}` : `套件「${suite.name}」执行未完成：${final.result ?? final.status}`);
      const reports = await apiTestApi.reports({ suiteId: suite.id });
      const latest = [...reports].sort((a, b) =>
        String(b.startedAt ?? b.createdAt ?? "").localeCompare(String(a.startedAt ?? a.createdAt ?? "")))[0];
      if (latest) setHistoryReport({ ...latest, ...await apiTestApi.report(latest.id), trigger: latest.trigger });
    } catch (err) {
      toast(err instanceof Error ? err.message : "执行失败");
    } finally {
      setRunning(null);
      reload();
    }
  };

  const remove = async (suite: ApiSuite) => {
    if (!confirmDelete(suite.name)) return;
    try {
      await apiTestApi.deleteSuite(suite.id);
      setData(data.filter((item) => item.id !== suite.id));
      toast("套件已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  const batchRemove = async () => {
    if (checked.size === 0 || !window.confirm(`确定删除选中的 ${checked.size} 个套件？`)) return;
    try {
      const result = await apiTestApi.batchDeleteSuites(Array.from(checked));
      toast(`已删除 ${result.deleted} 个套件`);
      setChecked(new Set());
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "批量删除失败");
    }
  };

  return (
    <>
      <Card>
        <Toolbar placeholder="搜索套件名称/标签" onSearch={setQuery} filters={<span />}>
          {checked.size > 0 && <Btn v="danger" size="sm" onClick={() => void batchRemove()}>批量删除（{checked.size}）</Btn>}
          <Btn size="sm" onClick={() => { setEditSuite(null); setEditOpen(true); }}>+ 新建套件</Btn>
        </Toolbar>
        <Table
          cols={["", "套件", "描述", "标签", "状态", "用例数量", "Cron", "上次结果", "创建时间"]}
          rows={list.map((suite) => [
            <input key="pick" type="checkbox" aria-label={`选择 ${suite.name}`}
              checked={checked.has(suite.id)} onChange={() => toggle(suite.id)} />,
            <span key="name" className="font-medium text-ink-800">{suite.name}</span>,
            <span key="desc" className="block max-w-56 truncate text-[11px] text-ink-500" title={suite.description}>{suite.description || "—"}</span>,
            <span key="tags" className="flex flex-wrap gap-1">{((suite.tags ?? []).length ? suite.tags! : ["未分类"]).map((tag) => <Tag key={tag} t={tag} c="gray" dot={false} />)}</span>,
            <Tag key="status" t={suite.status || "启用"} c={STATUS_TONE[suite.status] ?? "gray"} dot={false} />,
            <span key="count" className="tabular-nums">{suite.caseIds?.length ?? suite.count}</span>,
            <code key="cron" className="text-[11px]">{suite.cron}</code>,
            suite.lastResult || "—",
            <span key="created" className="text-[11px] text-ink-500">{suite.createdAt || "—"}</span>,
          ])}
          actions={(index) => {
            const suite = list[index];
            return (
              <>
                <Btn v="ghost" size="sm" onClick={() => { setEditSuite(suite); setEditOpen(true); }}>编辑</Btn>
                <Btn v="ghost" size="sm" onClick={() => setCasesSuite(suite)}>编辑用例</Btn>
                <Btn v="ghost" size="sm" onClick={() => setHistorySuiteId(suite.id)}>记录</Btn>
                <Btn v="secondary" size="sm" disabled={running === suite.id} onClick={() => setRunSuite(suite)}>
                  {running === suite.id ? "执行中…" : "立即执行"}
                </Btn>
                <Btn v="danger" size="sm" onClick={() => void remove(suite)}>删除</Btn>
              </>
            );
          }}
        />
      </Card>

      <SuiteEditModal open={editOpen} suite={editSuite} onClose={() => setEditOpen(false)} onSaved={reload} />
      <SuiteRunModal suite={runSuite} open={!!runSuite} onClose={() => setRunSuite(null)}
        onStart={(options) => { if (runSuite) void run(runSuite, options); }} />
      <SuiteCasesModal suite={casesSuite} cases={apiCases} scenarios={scenarios} open={!!casesSuite}
        onClose={() => setCasesSuite(null)} onSaved={reload} />
      <ExecutionHistoryModal open={!!historySuiteId} title="套件执行记录" suiteId={historySuiteId}
        onClose={() => setHistorySuiteId("")} />
      <ExecutionDetailDrawer report={historyReport} open={!!historyReport} readOnly
        onClose={() => setHistoryReport(null)} />
    </>
  );
}
