import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { apiTestApi, testcasesApi } from "@/api";
import type { ApiCatalog, ApiEndpoint, ApiExecution, CaseRunReport, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { ApiCaseBatchView } from "./ApiCaseBatchView";
import { Btn, Card } from "@/components/ui";
import { ApiCaseStats } from "./api/ApiCaseStats";
import { ApiCaseTree } from "./api/ApiCaseTree";
import { ApiEndpointCases } from "./api/ApiEndpointCases";
import { ApiCaseEditorModal } from "./api/ApiCaseEditorModal";
import { ApiCaseBatchBar } from "./api/ApiCaseBatchBar";
import { ApiCaseRunModal } from "./api/ApiCaseRunModal";
import { ExecutionDetailDrawer } from "./api/ExecutionDetailDrawer";
import { ExecutionHistoryModal } from "./api/ExecutionHistoryModal";
import { ApiWorkspaceDrawer } from "./api/ApiWorkspaceDrawer";
import { endpointKey, normalizedEndpointKey, splitEndpoint } from "./api/endpoint";

/** API 测试 → 接口用例：左侧接口树，右侧该接口下全部用例（AITS 式一对多布局）。 */
export function ApiCases() {
  const { data: cases, reload: reloadCases } = useAsync(
    () => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const { data: apiDefs } = useAsync(
    () => apiTestApi.definitions().catch(() => []), [], [] as ApiEndpoint[]);
  const { data: catalogs } = useAsync(
    () => apiTestApi.catalogs().catch(() => []), [], [] as ApiCatalog[]);
  const { toast } = useApp();
  const [searchParams] = useSearchParams();
  const [batchView, setBatchView] = useState(false);
  const [query, setQuery] = useState("");
  const [type, setType] = useState("全部类型");
  const [selectedEndpoint, setSelectedEndpoint] = useState(() => searchParams.get("endpoint") ?? "");
  const [checked, setChecked] = useState<Set<string>>(new Set());
  const [workspaceOpen, setWorkspaceOpen] = useState<{ tab: "overview" | "coverage" } | null>(null);
  const [editorOpen, setEditorOpen] = useState(false);
  const [editorMode, setEditorMode] = useState<"create" | "edit">("create");
  const [editorCase, setEditorCase] = useState<TestCase | null>(null);
  const [generating, setGenerating] = useState(false);
  const [runningId, setRunningId] = useState("");
  const [runReport, setRunReport] = useState<CaseRunReport | null>(null);
  const [runOpen, setRunOpen] = useState(false);
  const [runCaseId, setRunCaseId] = useState("");
  const [historyCaseId, setHistoryCaseId] = useState("");
  const [historyReport, setHistoryReport] = useState<ApiExecution | null>(null);

  const apiCases = useMemo(
    () => cases.filter((item) => (item.caseType ?? (item.relatedApi ? "api" : "functional")) === "api"),
    [cases],
  );

  const catalogByEndpoint = useMemo(() => {
    const map = new Map<string, string>();
    for (const api of apiDefs) {
      const catalog = api.catalogPath || api.module || "未归类";
      const keys = [`${api.method} ${api.path}`, normalizedEndpointKey(`${api.method} ${api.path}`)];
      for (const alias of api.aliases ?? []) {
        keys.push(`${api.method} ${alias}`, normalizedEndpointKey(`${api.method} ${alias}`));
      }
      for (const key of keys) map.set(key, catalog);
    }
    return map;
  }, [apiDefs]);
  const catalogOrder = useMemo(
    () => new Map(catalogs.map((item) => [item.path, Number(item.order ?? 999)])),
    [catalogs],
  );

  const endpoints = useMemo(() => {
    const keys = Array.from(new Set(apiCases.map((item) => endpointKey(item.relatedApi ?? ""))));
    return keys.sort((a, b) => a.localeCompare(b));
  }, [apiCases]);

  useEffect(() => {
    if (!selectedEndpoint && endpoints.length > 0) setSelectedEndpoint(endpoints[0]);
    if (selectedEndpoint && endpoints.length > 0 && !endpoints.includes(selectedEndpoint)) {
      const matched = endpoints.find((item) => normalizedEndpointKey(item) === normalizedEndpointKey(selectedEndpoint));
      setSelectedEndpoint(matched ?? endpoints[0]);
    }
  }, [endpoints, selectedEndpoint]);

  const endpointCases = apiCases.filter((item) => endpointKey(item.relatedApi ?? "") === selectedEndpoint);
  const { method, path } = splitEndpoint(selectedEndpoint);
  const selectedApi = apiDefs.find((item) => item.method === method && item.path === path);

  const toggleCheck = (id: string) => {
    const next = new Set(checked);
    if (next.has(id)) next.delete(id); else next.add(id);
    setChecked(next);
  };

  const openCreate = () => {
    setEditorCase(null);
    setEditorMode("create");
    setEditorOpen(true);
  };
  const openEdit = (item: TestCase) => {
    setEditorCase(item);
    setEditorMode("edit");
    setEditorOpen(true);
  };

  const remove = async (item: TestCase) => {
    if (!confirmDelete(item.title)) return;
    try {
      await testcasesApi.remove(item.id);
      toast("用例已删除");
      setChecked(new Set());
      reloadCases();
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };

  const generate = async () => {
    if (!method || !path) return;
    setGenerating(true);
    try {
      const result = await apiTestApi.generateCases({ method, path, run: false });
      toast(`已生成 ${result.created} 条用例草稿`);
      reloadCases();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败，请先确认接口已在扫描资产中登记");
    } finally {
      setGenerating(false);
    }
  };

  const showWorkspace = (tab: "overview" | "coverage" = "overview") => {
    if (!selectedApi) { toast("该接口尚未在接口台账中登记"); return; }
    setWorkspaceOpen({ tab });
  };

  const runCase = async (item: TestCase) => {
    setRunningId(item.id);
    setRunCaseId(item.id);
    try {
      const report = await testcasesApi.run(item.id, {
        force: item.relatedApi?.startsWith("DELETE"),
      });
      setRunReport(report);
      setRunOpen(true);
      reloadCases();
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setRunningId("");
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex gap-2">
        <Btn v={batchView ? "ghost" : "primary"} onClick={() => setBatchView(false)}>接口目录</Btn>
        <Btn v={batchView ? "primary" : "ghost"} onClick={() => setBatchView(true)}>跨接口批量执行</Btn>
      </div>
      {batchView ? <ApiCaseBatchView cases={cases} apiDefs={apiDefs} reloadCases={reloadCases} /> : <>
      <ApiCaseStats cases={apiCases} apiCount={apiDefs.length} />

      <Card>
        <div className="flex min-h-[580px]">
          <ApiCaseTree
            cases={apiCases} catalogByEndpoint={catalogByEndpoint} catalogOrder={catalogOrder}
            query={query} type={type}
            onQuery={setQuery} onType={setType}
            selectedEndpoint={selectedEndpoint} onSelectEndpoint={(endpoint) => {
              setSelectedEndpoint(endpoint);
              setChecked(new Set());
            }}
          />
          {selectedEndpoint ? (
            <ApiEndpointCases
              endpoint={selectedEndpoint} cases={endpointCases} api={selectedApi}
              checked={checked} onToggleCheck={toggleCheck} onSetChecked={setChecked}
              onEdit={openEdit} onCreate={openCreate} onDelete={(item) => void remove(item)}
              onRefresh={reloadCases} onGenerate={() => void generate()} onDetail={() => showWorkspace("overview")}
              onCoverage={() => showWorkspace("coverage")}
              onRun={(item) => void runCase(item)} runningId={runningId}
              onHistory={(item) => setHistoryCaseId(item.id)}
              generating={generating}
            />
          ) : (
            <div className="flex flex-1 flex-col items-center justify-center gap-1 text-center">
              <div className="text-[13px] font-medium text-ink-700">还没有接口用例</div>
              <div className="text-[11px] text-ink-400">先在「接口规范」按文档生成，或在「接口管理」按契约生成用例</div>
            </div>
          )}
        </div>
      </Card>

      <ApiCaseBatchBar
        selected={Array.from(checked)} cases={endpointCases}
        onClear={() => setChecked(new Set())}
        onChanged={() => { setChecked(new Set()); reloadCases(); }}
      />

      <ApiCaseEditorModal
        open={editorOpen} mode={editorMode} initial={editorCase}
        relatedApi={selectedEndpoint}
        onClose={() => setEditorOpen(false)}
        onSaved={reloadCases}
      />
      <ApiWorkspaceDrawer
        open={!!workspaceOpen} apiId={selectedApi?.id ?? ""} method={method} path={path}
        initialTab={workspaceOpen?.tab ?? "overview"} onClose={() => setWorkspaceOpen(null)}
        onChanged={reloadCases}
      />
      <ApiCaseRunModal report={runReport} open={runOpen} onClose={() => setRunOpen(false)}
        caseId={runCaseId} refreshKey={runReport?.lastRun?.at ?? ""}
        onSelectReport={setHistoryReport} />
      <ExecutionHistoryModal open={!!historyCaseId} title="用例执行记录" caseId={historyCaseId}
        onClose={() => setHistoryCaseId("")} />
      <ExecutionDetailDrawer report={historyReport} open={!!historyReport} readOnly
        onClose={() => setHistoryReport(null)} />
      </>}
    </div>
  );
}
