import { useState } from "react";
import { apiTestApi, coverageApi, tasksApi, testcasesApi } from "@/api";
import type { ApiSuite, CoverageTarget, TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Modal, Select } from "@/components/ui";
import { CoverageRunModal, type CoverageRunOptions } from "./coverage/CoverageRunModal";

/** 端点用例批量操作：加入套件、复制、删除、编排为场景。 */
export function ApiCaseBatchBar({ selected, cases, onClear, onChanged }: {
  selected: string[];
  cases: TestCase[];
  onClear: () => void;
  onChanged: () => void;
}) {
  const { toast, setDockOpen } = useApp();
  const [suiteOpen, setSuiteOpen] = useState(false);
  const [coverageOpen, setCoverageOpen] = useState(false);
  const [coverageTargets, setCoverageTargets] = useState<CoverageTarget[]>([]);
  const [suites, setSuites] = useState<ApiSuite[]>([]);
  const [suiteId, setSuiteId] = useState("");
  const [busy, setBusy] = useState(false);

  if (selected.length === 0) return null;
  const picked = cases.filter((item) => selected.includes(item.id));

  const openSuites = async () => {
    setSuiteOpen(true);
    try {
      const list = await apiTestApi.suites();
      setSuites(list);
      setSuiteId(list[0]?.id ?? "");
    } catch (e) {
      toast(e instanceof Error ? e.message : "加载套件失败");
    }
  };

  const addToSuite = async () => {
    const suite = suites.find((item) => item.id === suiteId);
    if (!suite) return;
    setBusy(true);
    try {
      const next = Array.from(new Set([...(suite.caseIds ?? []), ...selected]));
      await apiTestApi.updateSuite(suite.id, { caseIds: next });
      toast(`已加入套件「${suite.name}」，共 ${next.length} 条用例`);
      setSuiteOpen(false);
      onClear();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "加入套件失败");
    } finally {
      setBusy(false);
    }
  };

  const openCoverage = async () => {
    try {
      setCoverageTargets(await coverageApi.targets());
      setCoverageOpen(true);
    } catch (e) {
      toast(e instanceof Error ? e.message : "加载隔离服务失败");
    }
  };

  const runCoverage = async (options: CoverageRunOptions) => {
    setCoverageOpen(false);
    setBusy(true);
    setDockOpen(true);
    try {
      const task = await coverageApi.start({ ...options, scope: "partial", caseIds: selected });
      toast(`已提交覆盖率运行（${selected.length} 条用例），${task.name}`);
      void tasksApi.waitDone(task.id).then((final) => {
        toast(final.status === "已完成" ? `覆盖率运行完成：${final.result ?? ""}` : `覆盖率运行未完成：${final.result ?? final.status}`);
      });
    } catch (e) {
      toast(e instanceof Error ? e.message : "覆盖率运行失败");
    } finally {
      setBusy(false);
    }
  };

  const copy = async () => {
    setBusy(true);
    try {
      for (const item of picked) {
        await testcasesApi.create({
          title: `${item.title}（副本）`, module: item.module, type: item.type, priority: item.priority,
          precondition: item.precondition, steps: item.steps, expected: item.expected,
          source: item.source, owner: item.owner, caseType: "api", designMethod: item.designMethod,
          relatedApi: item.relatedApi, testData: item.testData, dbCheck: item.dbCheck,
          assertions: item.assertions, requestQuery: item.requestQuery,
          requestHeaders: item.requestHeaders ?? undefined, requestBody: item.requestBody ?? undefined,
        });
      }
      toast(`已复制 ${picked.length} 条用例`);
      onClear();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "批量复制失败");
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`确定删除选中的 ${picked.length} 条用例？`)) return;
    setBusy(true);
    try {
      for (const item of picked) await testcasesApi.remove(item.id);
      toast(`已删除 ${picked.length} 条用例`);
      onClear();
      onChanged();
    } catch (e) {
      toast(e instanceof Error ? e.message : "批量删除失败");
    } finally {
      setBusy(false);
    }
  };

  const makeScenario = async () => {
    setBusy(true);
    try {
      const scenario = await apiTestApi.createScenarioFromCases(selected);
      toast(`已创建场景草稿「${scenario.name}」，共 ${scenario.steps.length} 步`);
      onClear();
    } catch (e) {
      toast(e instanceof Error ? e.message : "编排场景失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="sticky bottom-3 z-20 flex flex-wrap items-center gap-2 rounded-xl border border-brand-200 bg-brand-50/95 px-3 py-2 shadow-card backdrop-blur">
        <span className="text-[11px] font-medium text-brand-700">已选 {selected.length} 条</span>
        <Btn v="secondary" size="sm" disabled={busy} onClick={() => void openSuites()}>加入测试套件</Btn>
        <Btn v="secondary" size="sm" disabled={busy} onClick={() => void makeScenario()}>一键编排为场景</Btn>
        <Btn v="secondary" size="sm" disabled={busy} onClick={() => void openCoverage()}>覆盖率运行</Btn>
        <Btn v="secondary" size="sm" disabled={busy} onClick={() => void copy()}>批量复制</Btn>
        <Btn v="danger" size="sm" disabled={busy} onClick={() => void remove()}>批量删除</Btn>
        <span className="flex-1" />
        <Btn v="ghost" size="sm" onClick={onClear}>取消</Btn>
      </div>

      <Modal open={suiteOpen} title="加入测试套件" onClose={() => setSuiteOpen(false)}
        footer={<>
          <Btn v="ghost" onClick={() => setSuiteOpen(false)}>取消</Btn>
          <Btn loading={busy} disabled={!suiteId} onClick={() => void addToSuite()}>加入</Btn>
        </>}>
        <div className="space-y-2">
          <div className="text-[11px] text-ink-500">选择目标套件，将选中的 {selected.length} 条用例追加进去。</div>
          <Select className="w-full" opts={suites.map((item) => item.name)} value={suites.find((item) => item.id === suiteId)?.name ?? ""}
            onChange={(e) => setSuiteId(suites.find((item) => item.name === e.target.value)?.id ?? "")} />
          {suites.length === 0 && <div className="text-[11px] text-ink-400">当前项目还没有套件，请先在「套件与定时任务」新建。</div>}
        </div>
      </Modal>
      <CoverageRunModal open={coverageOpen} targets={coverageTargets} scope="partial"
        onClose={() => setCoverageOpen(false)} onStart={(options) => void runCoverage(options)} />
    </>
  );
}
