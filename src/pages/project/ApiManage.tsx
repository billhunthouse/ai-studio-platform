import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiTestApi, testcasesApi, traceApi } from "@/api";
import type { ApiCaseGenResult } from "@/api/api-test";
import type { ApiEndpoint, HttpMethod } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Field, Input, Modal, Select, Table, Tag, Textarea, Toolbar } from "@/components/ui";
import { cx } from "@/lib/cx";
import { PerfImportModal } from "./api/PerfImportModal";

const METHODS: HttpMethod[] = ["GET", "POST", "PUT", "DELETE", "PATCH"];
const SAMPLE_YAML = `openapi: 3.0.3
info:
  title: 会员中心 API
  version: 1.0.0
paths:
  /api/v1/member/profile:
    get:
      summary: 获取会员信息
  /api/v1/member/points:
    get:
      summary: 积分明细
  /api/v1/member/benefits/{id}/claim:
    post:
      summary: 领取权益`;

export function ApiManage() {
  const { data, setData, loading } = useAsync(() => apiTestApi.definitions(), [], [] as ApiEndpoint[]);
  const { data: caseList, reload: reloadCases } = useAsync(() => testcasesApi.list().catch(() => []), [], []);
  // 测试义务：接口「该测什么」及覆盖判定（无扫描资产时为空，不报错）
  const { data: obligationData, reload: reloadObligations } = useAsync(
    () => traceApi.obligations().catch(() => null), [], null);
  const [genResult, setGenResult] = useState<ApiCaseGenResult | null>(null);
  const [genBusy, setGenBusy] = useState("");
  const [perfOpen, setPerfOpen] = useState(false);
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const imported = params.get("imported") === "1";
  const importedParam = params.get("count");
  const [module, setModule] = useState("全部");
  const [query, setQuery] = useState(() => params.get("q") ?? "");
  const [open, setOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [yaml, setYaml] = useState("");
  const [form, setForm] = useState({ method: "GET" as HttpMethod, path: "", name: "", module: "用户" });

  const modules = ["全部", ...Array.from(new Set(data.map((d) => d.module)))];
  const list = data.filter((d) => (module === "全部" || d.module === module) && (!query || d.path.includes(query) || d.summary.includes(query)));
  // 每个接口的关联用例数（relatedApi = "METHOD path"）
  const caseCount = new Map<string, number>();
  for (const c of caseList) {
    if (c.relatedApi) caseCount.set(c.relatedApi, (caseCount.get(c.relatedApi) ?? 0) + 1);
  }
  // 义务覆盖映射：METHOD path → 义务聚合
  const obligationByApi = new Map(
    (obligationData?.items ?? []).map((i) => [`${i.method} ${i.path}`, i]));
  const importedCount = data.filter((d) => d.source === "AI 导入" || d.source === "OpenAPI 导入").length;

  const create = async () => {
    if (!form.path.trim() || !form.name.trim()) { toast("请填写路径与名称"); return; }
    const item = await apiTestApi.create(form);
    setData([item, ...data]);
    setOpen(false);
    setForm({ method: "GET", path: "", name: "", module: "用户" });
    toast("接口已创建");
  };

  const doImport = async () => {
    try {
      const added = await apiTestApi.importYaml(yaml || SAMPLE_YAML);
      const fresh = await apiTestApi.definitions();
      setData(fresh);
      setImportOpen(false);
      setYaml("");
      toast(`已导入 ${added.length} 个接口`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导入失败");
    }
  };

  /** 契约驱动生成接口用例（草稿待评审）+ 自检执行 */
  const genCases = async (d: ApiEndpoint, obligationType = "") => {
    setGenBusy(d.id);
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
  const SUPPORTED_GAPS = new Set(["money_precision", "page_boundary", "no_side_effect"]);
  const fillGap = (d: ApiEndpoint) => {
    const ob = obligationByApi.get(`${d.method} ${d.path}`);
    // 优先挑支持定向生成的缺口；都没有就提示
    const gaps = ob?.obligations.filter((o) => o.status === "gap") ?? [];
    const gap = gaps.find((o) => SUPPORTED_GAPS.has(o.type)) ?? gaps[0];
    if (!gap) return;
    if (!SUPPORTED_GAPS.has(gap.type)) {
      toast(`「${gap.label}」定向生成尚未支持，可用「生成用例」全量生成`);
      return;
    }
    void genCases(d, gap.type);
  };

  const [syncing, setSyncing] = useState(false);
  /** 把代码扫描的接口（trace_apis）同步进接口管理：幂等，按服务分组 */
  const syncTrace = async () => {
    setSyncing(true);
    try {
      const r = await apiTestApi.syncTrace();
      setData(await apiTestApi.definitions());
      toast(r.created > 0
        ? `已同步 ${r.created} 个扫描接口（跳过已有 ${r.skipped} 个），按服务分组展示`
        : `没有新增：${r.total} 个扫描接口均已在列表中`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "同步失败");
    } finally {
      setSyncing(false);
    }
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
      <div className="grid grid-cols-4 gap-4">
        <Card title="接口目录">
          {modules.map((d) => (
            <button key={d} onClick={() => setModule(d)} className={cx("w-full text-left py-1.5 text-xs hover:text-brand-600", module === d && "text-brand-600 font-medium")}>
              ▸ {d} <span className="text-ink-500">({d === "全部" ? data.length : data.filter((x) => x.module === d).length})</span>
            </button>
          ))}
        </Card>
        <Card className="col-span-3">
          <Toolbar placeholder="搜索路径/名称" onSearch={setQuery} filters={<span />}>
            <Btn v="secondary" size="sm" loading={syncing} onClick={() => void syncTrace()}
              title="把代码扫描出的接口加载进来（幂等，按服务分组，仅当前项目）">同步扫描接口</Btn>
            <Btn v="secondary" size="sm" onClick={() => setPerfOpen(true)}>导入到性能测试</Btn>
            <Btn v="secondary" size="sm" onClick={() => setImportOpen(true)}>导入 OpenAPI</Btn>
            <Btn size="sm" onClick={() => setOpen(true)}>+ 新建接口</Btn>
          </Toolbar>
          <Table
            cols={["方法", "路径", "名称", "用例", "义务覆盖", "状态", "创建人"]}
            rows={list.map((d) => {
              const ob = obligationByApi.get(`${d.method} ${d.path}`);
              return [
                d.method,
                <code key="p">{d.path}</code>,
                d.summary,
                <span key="c" className="tabular-nums text-[11px] text-ink-500">
                  {caseCount.get(`${d.method} ${d.path}`) ?? 0} 条
                </span>,
                ob ? (
                  <span key="ob" className="flex items-center gap-1"
                    title={ob.obligations.filter((o) => o.status === "gap")
                      .map((o) => `缺口：${o.label}（${o.reason}）`).join("\n") || "义务全部覆盖"}>
                    <Tag t={`${ob.covered}/${ob.obligations.length}`}
                      c={ob.gap === 0 ? "green" : "amber"} dot={false} />
                    {ob.gap > 0 && <span className="text-[10px] text-amber-600">缺 {ob.gap}</span>}
                  </span>
                ) : <span key="ob" className="text-[10px] text-ink-300">—</span>,
                d.status,
                d.creator,
              ];
            })}
            loading={loading}
            empty="还没有接口定义"
            emptyGuide={{
              title: "还没有接口定义",
              description: "这里是接口目录，接口用例与调试都基于接口定义。第一步：导入 OpenAPI 文档，或到「需求管理 → 需求详情 → 接口设计」一键导入。",
              actionText: "导入 OpenAPI",
              onAction: () => setImportOpen(true),
              linkText: "去需求管理导入",
              onLink: () => navigate(`/project/${projectId}/requirements`),
            }}
            actions={(i) => (
              <>
                {obligationByApi.get(`${list[i].method} ${list[i].path}`)?.gap ? (
                  <Btn v="secondary" size="sm" loading={genBusy === list[i].id}
                    title="按测试义务缺口定向生成用例（试点：金额精度）"
                    onClick={() => fillGap(list[i])}>补缺口</Btn>
                ) : null}
                <Btn v="secondary" size="sm" loading={genBusy === list[i].id}
                  title="按接口契约生成校验点用例（草稿待评审）并立即自检执行"
                  onClick={() => void genCases(list[i])}>生成用例</Btn>
                <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${projectId}/api/debug?path=${encodeURIComponent(list[i].path)}&method=${list[i].method}`)}>调试</Btn>
                <Btn v="danger" size="sm" onClick={() => remove(list[i].id)}>删除</Btn>
              </>
            )}
          />
        </Card>
      </div>

      <Modal open={open} title="新建接口" onClose={() => setOpen(false)} footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={create}>创建</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-3">
            <Field label="方法"><Select opts={METHODS} className="w-full" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value as HttpMethod })} /></Field>
            <Field label="模块"><Input className="w-full" value={form.module} onChange={(e) => setForm({ ...form, module: e.target.value })} /></Field>
            <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          </div>
          <Field label="路径"><Input className="w-full font-mono" value={form.path} onChange={(e) => setForm({ ...form, path: e.target.value })} placeholder="/api/v1/..." /></Field>
        </div>
      </Modal>

      <Modal open={importOpen} title="导入 OpenAPI" onClose={() => setImportOpen(false)} width="max-w-2xl" footer={<><Btn v="ghost" onClick={() => setYaml(SAMPLE_YAML)}>填入示例</Btn><Btn v="ghost" onClick={() => setImportOpen(false)}>取消</Btn><Btn onClick={doImport}>解析并导入</Btn></>}>
        <Field label="OpenAPI 3.0 YAML" hint="仅解析 paths 下的接口定义，已存在的同方法同路径会跳过">
          <Textarea className="w-full h-72 font-mono text-[11px]" value={yaml} onChange={(e) => setYaml(e.target.value)} placeholder="粘贴 OpenAPI 3.0 文档…" spellCheck={false} />
        </Field>
      </Modal>

      {/* 用例生成 + 自检结果 */}
      <Modal open={!!genResult} title="接口用例生成 · 自检结果" onClose={() => setGenResult(null)} width="max-w-3xl">
        {genResult && (
          <div className="space-y-3">
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[12px] text-ink-700">{genResult.message}</div>
            <div className="max-h-[55vh] space-y-2 overflow-auto">
              {genResult.cases.map((c) => {
                const run = genResult.runs.find((r) => r.caseId === c.id);
                return (
                  <div key={c.id} className="rounded-lg border border-line px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
                      <span className="text-[12px] font-medium text-ink-800">{c.title}</span>
                      <Tag t={c.type} dot={false} />
                      <Tag t={c.priority} dot={false} />
                      {run && <Tag t={run.verdict} dot={false} />}
                    </div>
                    {/* 校验点（生成即具体可见） */}
                    <div className="mt-1.5 space-y-0.5 pl-1">
                      {c.assertions.map((a, i) => {
                        const r = run?.assertions?.[i];
                        return (
                          <div key={i} className="flex items-center gap-1.5 font-mono text-[10px] text-ink-600">
                            {run && (
                              <span className={r?.pass ? "text-emerald-600" : "text-rose-600"}>
                                {r?.pass ? "✓" : "✗"}
                              </span>
                            )}
                            <span className="text-ink-400">{a.type}</span>
                            <span>{a.expression !== "-" ? a.expression : ""}</span>
                            <span className="text-ink-500">期望 {a.expected}</span>
                            {run && !r?.pass && <span className="text-rose-600">实际 {r?.actual}</span>}
                          </div>
                        );
                      })}
                    </div>
                    {run && run.verdict !== "通过" && run.detail && (
                      <div className="mt-1.5 rounded bg-rose-50 px-2 py-1 text-[10px] text-rose-700">{run.detail}</div>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="text-[10px] text-ink-400">用例状态为「草稿」，前往 测试用例 → 用例评审 通过后进入正式库</div>
          </div>
        )}
      </Modal>
      <PerfImportModal open={perfOpen} apis={data} onClose={() => setPerfOpen(false)} />
    </div>
  );
}
