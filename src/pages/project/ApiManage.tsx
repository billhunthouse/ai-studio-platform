import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiTestApi, coverageApi, testcasesApi, traceApi } from "@/api";
import type { ApiCaseGenResult } from "@/api/api-test";
import type { ApiCatalog, ApiCatalogAutoPreview, ApiDuplicateResult, ApiEndpoint, HttpMethod } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { ApiCatalogTree, catalogPathOf } from "./api/ApiCatalogTree";
import { ApiManageTable, SUPPORTED_GAP_TYPES } from "./ApiManageTable";
import { ApiManageDialogs } from "./ApiManageDialogs";
import { ApiWorkspaceDrawer } from "./api/ApiWorkspaceDrawer";
import { Btn, Card, Input, Select, Toolbar } from "@/components/ui";

const SOURCE_OPTIONS = ["全部来源", "规范", "代码扫描", "需求设计", "手工维护"];
const SOURCE_TYPE: Record<string, string> = {
  "规范": "SPEC", "代码扫描": "CODE_SCAN", "需求设计": "DOC_PARSE", "手工维护": "HUMAN",
};
export function ApiManage() {
  const { data, setData, loading, reload } = useAsync(() => apiTestApi.definitions(), [], [] as ApiEndpoint[]);
  const { data: catalogs, reload: reloadCatalogs } = useAsync(
    () => apiTestApi.catalogs().catch(() => []), [], [] as ApiCatalog[]);
  const { data: caseList, reload: reloadCases } = useAsync(() => testcasesApi.list().catch(() => []), [], []);
  // 测试义务：接口「该测什么」及覆盖判定（无扫描资产时为空，不报错）
  const { data: obligationData, reload: reloadObligations } = useAsync(
    () => traceApi.obligations().catch(() => null), [], null);
  const { data: coverageData, reload: reloadCoverage } = useAsync(
    () => coverageApi.endpointSummaries().catch(() => null), [], null);
  const [genResult, setGenResult] = useState<ApiCaseGenResult | null>(null);
  const [workspace, setWorkspace] = useState<{ api: ApiEndpoint; tab: "overview" | "coverage" } | null>(null);
  const [genEndpoint, setGenEndpoint] = useState("");
  const [genBusy, setGenBusy] = useState("");
  const [perfOpen, setPerfOpen] = useState(false);
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const imported = params.get("imported") === "1";
  const importedParam = params.get("count");
  const [catalog, setCatalog] = useState("");
  const [serviceFilter, setServiceFilter] = useState("全部服务");
  const [sortMode, setSortMode] = useState<"resource" | "recent" | "attention">("resource");
  const [duplicates, setDuplicates] = useState<ApiDuplicateResult | null>(null);
  const [duplicateOpen, setDuplicateOpen] = useState(false);
  const [duplicateBusy, setDuplicateBusy] = useState(false);
  const [renameFrom, setRenameFrom] = useState("");
  const [renameTo, setRenameTo] = useState("");
  const [renameOpen, setRenameOpen] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const [addParent, setAddParent] = useState("");
  const [addPath, setAddPath] = useState("");
  const [adding, setAdding] = useState(false);
  const [autoOpen, setAutoOpen] = useState(false);
  const [autoPreview, setAutoPreview] = useState<ApiCatalogAutoPreview | null>(null);
  const [autoLoading, setAutoLoading] = useState(false);
  const [autoApplying, setAutoApplying] = useState(false);
  const [sourceFilter, setSourceFilter] = useState("全部来源");
  const [query, setQuery] = useState(() => params.get("q") ?? "");
  const [open, setOpen] = useState(false);
  const [syncOpen, setSyncOpen] = useState(false);
  const [sourceEndpoint, setSourceEndpoint] = useState<ApiEndpoint | null>(null);
  const [form, setForm] = useState({ method: "GET" as HttpMethod, path: "", name: "", module: "用户" });

  const services = ["全部服务", ...Array.from(new Set(
    data.flatMap((d) => [d.service, ...(d.services ?? [])])
      .filter((value): value is string => Boolean(value)),
  ))];
  const methodOrder: Record<string, number> = { GET: 1, POST: 2, PUT: 3, PATCH: 4, DELETE: 5 };
  const list = data.filter((d) => {
    const path = catalogPathOf(d);
    if (catalog && path !== catalog && !path.startsWith(`${catalog}/`)) return false;
    if (serviceFilter !== "全部服务" && d.service !== serviceFilter && !(d.services ?? []).includes(serviceFilter)) return false;
    if (query && !d.path.includes(query) && !d.summary.includes(query)) return false;
    if (sourceFilter !== "全部来源" && !(d.sources ?? []).some((ref) => ref.type === SOURCE_TYPE[sourceFilter])) return false;
    return true;
  }).sort((a, b) => {
    if (sortMode === "recent") {
      return String(b.lastSeenAt || "").localeCompare(String(a.lastSeenAt || ""));
    }
    if (sortMode === "attention") {
      const rank = (item: ApiEndpoint) => item.status === "待调试" ? 0 : item.status === "启用" ? 1 : 2;
      return rank(a) - rank(b) || a.path.localeCompare(b.path) || (methodOrder[a.method] ?? 9) - (methodOrder[b.method] ?? 9);
    }
    return a.path.localeCompare(b.path) || (methodOrder[a.method] ?? 9) - (methodOrder[b.method] ?? 9);
  });
  // 每个接口的关联用例数（relatedApi = "METHOD path"）
  const caseCount = new Map<string, number>();
  for (const c of caseList) {
    if (c.relatedApi) caseCount.set(c.relatedApi, (caseCount.get(c.relatedApi) ?? 0) + 1);
  }
  // 义务覆盖映射：METHOD path → 义务聚合
  const obligationByApi = new Map(
    (obligationData?.items ?? []).map((i) => [`${i.method} ${i.path}`, i]));
  const importedCount = data.filter((d) => d.source === "AI 导入" || d.source === "OpenAPI 导入").length;
  const coverageByApi = useMemo(
    () => new Map((coverageData?.items ?? []).map((item) => [item.apiId, item])),
    [coverageData],
  );

  const openDuplicates = async () => {
    try {
      setDuplicates(await apiTestApi.duplicates());
      setDuplicateOpen(true);
    } catch (error) {
      toast(error instanceof Error ? error.message : "疑似重复检测失败");
    }
  };
  const mergeDuplicate = async (targetId: string, sourceId: string) => {
    setDuplicateBusy(true);
    try {
      await apiTestApi.mergeDuplicates(targetId, sourceId);
      await reload();
      setDuplicates(await apiTestApi.duplicates());
      toast("已合并重复接口");
    } catch (error) {
      toast(error instanceof Error ? error.message : "合并失败");
      throw error;
    } finally {
      setDuplicateBusy(false);
    }
  };
  const openRename = (path: string) => {
    setRenameFrom(path);
    setRenameTo(path);
    setRenameOpen(true);
  };
  const doRename = async () => {
    const target = renameTo.trim();
    if (!target || target === renameFrom) { setRenameOpen(false); return; }
    setRenaming(true);
    try {
      const result = await apiTestApi.renameCatalog(renameFrom, target);
      if (catalog === renameFrom || catalog.startsWith(`${renameFrom}/`)) {
        setCatalog(target + catalog.slice(renameFrom.length));
      }
      await Promise.all([reload(), reloadCatalogs()]);
      toast(`已更新 ${result.updated} 个接口的目录`);
      setRenameOpen(false);
    } catch (error) {
      toast(error instanceof Error ? error.message : "目录重命名失败");
    } finally {
      setRenaming(false);
    }
  };
  const openAddCatalog = (parentPath = "") => {
    setAddParent(parentPath);
    setAddPath(parentPath ? `${parentPath}/` : "");
    setAddOpen(true);
  };
  const doAddCatalog = async () => {
    const path = addPath.trim();
    if (!path) { toast("请填写目录路径"); return; }
    setAdding(true);
    try {
      await apiTestApi.createCatalog(path);
      await reloadCatalogs();
      setCatalog(path);
      toast("目录已创建");
      setAddOpen(false);
    } catch (error) {
      toast(error instanceof Error ? error.message : "创建目录失败");
    } finally {
      setAdding(false);
    }
  };
  const openAutoCatalog = async () => {
    setAutoLoading(true);
    setAutoOpen(true);
    try {
      setAutoPreview(await apiTestApi.autoCatalogPreview());
    } catch (error) {
      toast(error instanceof Error ? error.message : "生成目录建议失败");
      setAutoOpen(false);
    } finally {
      setAutoLoading(false);
    }
  };
  const applyAutoCatalog = async () => {
    setAutoApplying(true);
    try {
      const result = await apiTestApi.autoCatalogApply();
      await Promise.all([reload(), reloadCatalogs()]);
      toast(`已调整 ${result.updated} 个接口的目录`);
      setAutoOpen(false);
    } catch (error) {
      toast(error instanceof Error ? error.message : "应用目录建议失败");
    } finally {
      setAutoApplying(false);
    }
  };

  const create = async () => {
    if (!form.path.trim() || !form.name.trim()) { toast("请填写路径与名称"); return; }
    const item = await apiTestApi.create(form);
    const fresh = await apiTestApi.definitions();
    setData(fresh);
    setOpen(false);
    setForm({ method: "GET", path: "", name: "", module: "用户" });
    toast(item.merged ? "已合并到已有接口" : "接口已创建");
  };

  /** 契约驱动生成接口用例（草稿待评审）+ 自检执行 */
  const genCases = async (d: ApiEndpoint, obligationType = "") => {
    setGenBusy(d.id);
    setGenEndpoint(`${d.method} ${d.path}`);
    try {
      const r = await apiTestApi.generateCases({
        apiId: d.traceId ?? "", method: d.method, path: d.path, run: true,
        ...(obligationType ? { obligationType } : {}),
      });
      setGenResult(r);
      reloadCases();
      reloadObligations();
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setGenBusy("");
    }
  };

  /** 义务定向补缺口：取该接口第一个缺口义务，定向生成（支持 金额精度/分页边界/负向无副作用） */
  const fillGap = (d: ApiEndpoint) => {
    const ob = obligationByApi.get(`${d.method} ${d.path}`);
    // 优先挑支持定向生成的缺口；都没有就提示
    const gaps = ob?.obligations.filter((o) => o.status === "gap") ?? [];
    const gap = gaps.find((o) => SUPPORTED_GAP_TYPES.has(o.type)) ?? gaps[0];
    if (!gap) return;
    if (!SUPPORTED_GAP_TYPES.has(gap.type)) {
      toast(`「${gap.label}」定向生成尚未支持，可用「生成用例」全量生成`);
      return;
    }
    void genCases(d, gap.type);
  };

  const remove = async (id: string) => {
    const target = data.find((x) => x.id === id);
    if (!confirmDelete(target?.path ?? id)) return;
    await apiTestApi.remove(id);
    setData(data.filter((d) => d.id !== id));
    toast("接口已删除");
  };

  return (
    <div className="space-y-3">
      {imported && <div className="bg-emerald-50 border border-emerald-200 text-emerald-700 text-xs rounded-md px-4 py-2">{(() => { const n = importedParam ? Number(importedParam) : importedCount; return n ? `已从「接口设计生成」导入 ${n} 个接口定义` : "接口已存在，未新增"; })()}</div>}
      <div className="flex flex-col gap-4 lg:flex-row">
        <Card title="接口目录" className="lg:w-56 lg:shrink-0" bodyClassName="p-2">
          <ApiCatalogTree endpoints={data} catalogs={catalogs} selected={catalog}
            onSelect={setCatalog} onRename={openRename} onAdd={openAddCatalog} onAuto={() => void openAutoCatalog()}
            onReorder={async (items) => {
              try {
                await apiTestApi.reorderCatalogs(items);
                await reloadCatalogs();
              } catch (error) {
                toast(error instanceof Error ? error.message : "目录排序保存失败");
              }
            }} />
        </Card>
        <Card className="min-w-0 flex-1">
          <Toolbar placeholder="搜索路径/名称" onSearch={setQuery}
            filters={<div className="flex items-center gap-2">
              <Select opts={SOURCE_OPTIONS} value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} />
              <Select opts={services} value={serviceFilter} onChange={(e) => setServiceFilter(e.target.value)} />
              <Select opts={["资源顺序", "最近更新", "待调试优先"]}
                value={sortMode === "resource" ? "资源顺序" : sortMode === "recent" ? "最近更新" : "待调试优先"}
                onChange={(e) => setSortMode(e.target.value === "最近更新" ? "recent" : e.target.value === "待调试优先" ? "attention" : "resource")} />
            </div>}>
            <Btn v="secondary" size="sm" onClick={() => void openDuplicates()}>疑似重复</Btn>
            <Btn v="secondary" size="sm" onClick={() => setSyncOpen(true)}
              title="先预览新增/更新/失效/冲突，再选择合并策略">同步扫描接口</Btn>
            <Btn v="secondary" size="sm" onClick={() => setPerfOpen(true)}>导入到性能测试</Btn>
            <Btn size="sm" onClick={() => setOpen(true)}>+ 新建接口</Btn>
          </Toolbar>
          <ApiManageTable
            list={list} loading={loading} caseCount={caseCount} obligationByApi={obligationByApi}
            genBusy={genBusy}
            onGap={(item) => void fillGap(item)}
            onGen={(item) => void genCases(item)}
            onDebug={(item) => navigate(`/project/${projectId}/api/debug?path=${encodeURIComponent(item.path)}&method=${item.method}`)}
            onRemove={(id) => void remove(id)}
            onSources={() => navigate(`/project/${projectId}/api/sources`)}
            onSource={setSourceEndpoint}
            onWorkspace={(api, tab = "overview") => setWorkspace({ api, tab })}
            coverageByApi={coverageByApi}
          />
        </Card>
      </div>

      <ApiManageDialogs
        createOpen={open} onCloseCreate={() => setOpen(false)} form={form} onForm={setForm} onCreate={() => void create()}
        genResult={genResult} onCloseGen={() => setGenResult(null)}
        onOpenCases={() => navigate(`/project/${projectId}/api/cases${genEndpoint ? `?endpoint=${encodeURIComponent(genEndpoint)}` : ""}`)}
        perfOpen={perfOpen} onClosePerf={() => setPerfOpen(false)} apis={data}
        syncOpen={syncOpen} onCloseSync={() => setSyncOpen(false)} onSyncApplied={() => { void reload(); }}
        sourceEndpoint={sourceEndpoint} onCloseSource={() => setSourceEndpoint(null)}
        duplicateOpen={duplicateOpen} duplicates={duplicates} duplicateBusy={duplicateBusy}
        onCloseDuplicate={() => setDuplicateOpen(false)} onMergeDuplicate={mergeDuplicate}
        renameOpen={renameOpen} renameFrom={renameFrom} renameTo={renameTo} renaming={renaming}
        onCloseRename={() => setRenameOpen(false)} onRenameTo={setRenameTo} onRename={() => void doRename()}
        addOpen={addOpen} addPath={addPath} addParent={addParent} adding={adding}
        onCloseAdd={() => setAddOpen(false)} onAddPath={setAddPath} onAdd={() => void doAddCatalog()}
        autoOpen={autoOpen} autoPreview={autoPreview} autoLoading={autoLoading} autoApplying={autoApplying}
        onCloseAuto={() => setAutoOpen(false)} onApplyAuto={() => void applyAutoCatalog()}
      />
      <ApiWorkspaceDrawer
        open={!!workspace}
        apiId={workspace?.api.id ?? ""}
        method={workspace?.api.method ?? ""}
        path={workspace?.api.path ?? ""}
        initialTab={workspace?.tab ?? "overview"}
        onClose={() => setWorkspace(null)}
        onChanged={() => { void reload(); void reloadCases(); void reloadObligations(); void reloadCoverage(); }}
      />
    </div>
  );
}
