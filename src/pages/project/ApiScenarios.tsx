import { useEffect, useMemo, useState } from "react";
import { apiTestApi, tasksApi, testcasesApi } from "@/api";
import type { ApiExecution, ApiScenario, ScenarioGenerationResult, TestCase } from "@/api/types";
import { ExecutionDetailDrawer } from "./api/ExecutionDetailDrawer";
import { ExecutionHistoryModal } from "./api/ExecutionHistoryModal";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card } from "@/components/ui";
import { ScenarioList } from "./api/ScenarioList";
import { ScenarioEditor } from "./api/ScenarioEditor";
import { ScenarioSourceModal } from "./api/ScenarioSourceModal";
import { ScenarioRunModal } from "./api/ScenarioRunModal";
import { SmartScenarioModal } from "./api/SmartScenarioModal";

/** API 测试 → 场景用例：左列表 + 右编排，支持从功能用例/接口用例生成。 */
export function ApiScenarios() {
  const { data: scenarios, reload } = useAsync(() => apiTestApi.scenarios().catch(() => []), [], [] as ApiScenario[]);
  const { data: cases } = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { toast, setDockOpen } = useApp();
  const [selectedId, setSelectedId] = useState("");
  const [query, setQuery] = useState("");
  const [dirty, setDirty] = useState(false);
  const [sourceType, setSourceType] = useState<"functional_case" | "api_case" | null>(null);
  const [smartOpen, setSmartOpen] = useState(false);
  const [runReport, setRunReport] = useState<ApiExecution | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [historyScenarioId, setHistoryScenarioId] = useState("");
  const [historyReport, setHistoryReport] = useState<ApiExecution | null>(null);

  const selected = scenarios.find((item) => item.id === selectedId) ?? scenarios[0];
  useEffect(() => {
    if (!selectedId && scenarios.length > 0) setSelectedId(scenarios[0].id);
    if (selectedId && scenarios.length > 0 && !scenarios.some((item) => item.id === selectedId)) {
      setSelectedId(scenarios[0].id);
    }
  }, [scenarios, selectedId]);

  const functionalCases = useMemo(
    () => cases.filter((item) => (item.caseType ?? (item.relatedApi ? "api" : "functional")) === "functional"),
    [cases],
  );
  const apiCases = useMemo(
    () => cases.filter((item) => (item.caseType ?? (item.relatedApi ? "api" : "functional")) === "api"),
    [cases],
  );

  const select = (id: string) => {
    if (dirty && !window.confirm("当前场景有未保存修改，切换后修改将丢失。确定继续？")) return;
    setDirty(false);
    setSelectedId(id);
  };

  const createManual = async () => {
    try {
      const scenario = await apiTestApi.createScenario({ name: "未命名场景", sourceType: "manual" });
      await reload();
      setSelectedId(scenario.id);
      toast("场景已创建，请添加步骤");
    } catch (e) {
      toast(e instanceof Error ? e.message : "创建失败");
    }
  };

  const onGenerated = async (result: ScenarioGenerationResult) => {
    await reload();
    setSelectedId(result.existingId || result.id);
    if (result.warnings.length > 0) toast(`${result.warnings.length} 条未映射/来源警告，请检查步骤`);
  };

  const save = async (patch: { name: string; description: string; variables: ApiScenario["variables"]; steps: ApiScenario["steps"] }) => {
    if (!selected) throw new Error("请先选择场景");
    try {
      await apiTestApi.updateScenario(selected.id, patch);
      setDirty(false);
      await reload();
      toast("场景已保存");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
      throw e;
    }
  };

  const remove = async () => {
    if (!selected || !confirmDelete(selected.name)) return;
    try {
      await apiTestApi.deleteScenario(selected.id);
      setSelectedId("");
      await reload();
      toast("场景已删除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  const run = async () => {
    if (!selected) return;
    setRunning(true);
    setDockOpen(true);
    try {
      const task = await apiTestApi.runScenario(selected.id);
      const final = await tasksApi.waitDone(task.id);
      const reports = await apiTestApi.reports({ executionType: "场景" });
      const report = reports
        .filter((item) => item.scenarioId === selected.id)
        .sort((a, b) => String(b.createdAt ?? "").localeCompare(String(a.createdAt ?? "")))[0];
      if (report) {
        setRunReport(report);
        setRunOpen(true);
      } else {
        toast(final.status === "已完成" ? `执行完成：${final.result ?? ""}` : `执行未完成：${final.result ?? final.status}`);
      }
      await reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-[12px] text-ink-500">场景用例把多个接口编排为业务流程，支持变量传递与逐步断言。</span>
        <span className="flex-1" />
        <Btn size="sm" onClick={() => setSmartOpen(true)}>智能编排</Btn>
        <Btn v="secondary" size="sm" onClick={() => setSourceType("functional_case")}>从功能用例生成</Btn>
        <Btn v="secondary" size="sm" onClick={() => setSourceType("api_case")}>从接口用例编排</Btn>
        {selected && <Btn v="secondary" size="sm" onClick={() => setHistoryScenarioId(selected.id)}>执行记录</Btn>}
        <Btn size="sm" onClick={() => void createManual()}>+ 新建场景</Btn>
        {selected && <Btn v="danger" size="sm" onClick={() => void remove()}>删除</Btn>}
        {selected && <Btn size="sm" loading={running} onClick={() => {
          if (dirty) {
            toast("场景有未保存修改，请点击右侧「运行」自动保存后执行，或先保存场景");
            return;
          }
          void run();
        }}>运行场景</Btn>}
      </div>

      <Card>
        <div className="flex min-h-[600px]">
          <ScenarioList scenarios={scenarios} selectedId={selected?.id ?? ""} onSelect={select}
            query={query} onQuery={setQuery} />
          {selected ? (
            <ScenarioEditor scenario={selected} onSave={save} onRun={() => void run()}
              onDirtyChange={setDirty} />
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-2 text-center">
              <div className="text-[13px] font-medium text-ink-700">还没有场景用例</div>
              <div className="text-[11px] text-ink-400">从功能用例生成、从接口用例编排，或手动新建一个场景</div>
              <div className="mt-2 flex gap-2">
                <Btn v="secondary" size="sm" onClick={() => setSourceType("functional_case")}>从功能用例生成</Btn>
                <Btn v="secondary" size="sm" onClick={() => setSourceType("api_case")}>从接口用例编排</Btn>
                <Btn size="sm" onClick={() => void createManual()}>手动新建</Btn>
              </div>
            </div>
          )}
        </div>
      </Card>

      {sourceType && (
        <ScenarioSourceModal open type={sourceType}
          cases={sourceType === "functional_case" ? functionalCases : apiCases}
          onClose={() => setSourceType(null)} onGenerated={(result) => void onGenerated(result)} />
      )}
      <ScenarioRunModal report={runReport} open={runOpen} onClose={() => setRunOpen(false)}
        scenarioId={selected?.id} onSelectReport={setHistoryReport} />
      <ExecutionHistoryModal open={!!historyScenarioId} title="场景执行记录" scenarioId={historyScenarioId}
        onClose={() => setHistoryScenarioId("")} />
      <ExecutionDetailDrawer report={historyReport} open={!!historyReport} readOnly
        onClose={() => setHistoryReport(null)} />
      <SmartScenarioModal open={smartOpen} onClose={() => setSmartOpen(false)}
        onGenerated={(result) => void onGenerated(result)} />
    </div>
  );
}
