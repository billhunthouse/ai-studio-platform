import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { apiTestApi, appAutoApi, defectsApi, testcasesApi, webuiApi } from "@/api";
import type { UiRunOneResult } from "@/api/webui";
import type { AppCaseRunResult, AppEnvironment, Device } from "@/api/app-types";
import type { CaseRunReport, Defect, RunReview, TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Icon, Input, Modal, Select, Tag, Textarea } from "@/components/ui";
import { StepShotsGallery } from "@/components/business";

const CASE_TYPE_CN = { api: "API 测试", functional: "功能测试" } as const;
const caseTypeOf = (c: TestCase): "api" | "functional" => {
  if (c.caseType === "api") return "api";
  return "functional";
};
const CASE_KIND_LABEL: Record<string, string> = {
  api: "API 测试", functional: "功能测试", unit: "单元测试", pytest: "单元测试", mp: "小程序", app: "App",
};
const verdictTone = (v?: string) =>
  v === "通过" ? "green" : v === "不符" || v === "失败" ? "red" : v === "跳过" || v === "阻塞" ? "amber" : "blue";

type ExecutorItem = {
  key: string; label: string; framework: string; desc: string; caseTypes: string[]; available: boolean;
  environment?: {
    ready: boolean; reason: string; serverUrl: string;
    checks: Array<{ key: string; label: string; ok: boolean; hint: string }>;
  };
};
type ExecutorInfo = {
  items: ExecutorItem[]; platforms: string[]; defaultKey: string | null;
  recommendations: Record<string, string | null>;
};

/** 按用例类型 + 项目探测推荐，选中当前应使用的执行器（不硬编码）。 */
const pickExecutorKey = (info: ExecutorInfo | null, c: TestCase): string => {
  const fallback = caseTypeOf(c) === "api" ? "api" : "webui";
  if (!info) return fallback;
  const recommended = info.recommendations[caseTypeOf(c)] ?? info.defaultKey ?? fallback;
  // 推荐的执行器没注册时才回退，保证下拉里一定选得到
  return info.items.some((p) => p.key === recommended) ? recommended : fallback;
};

/** 运行结论评审卡：分层展示协议层/落库校验结论，标出假通过风险 */
function RunReviewCard({ review }: { review?: RunReview }) {
  if (!review?.checkpoints?.length) return null;
  return (
    <div className="rounded-lg border border-line bg-ink-50/60 px-3 py-2">
      <div className="mb-1.5 flex flex-wrap items-center gap-2 text-[10px] font-semibold text-ink-500">
        运行结论评审
        <Tag t={review.verdict} c={verdictTone(review.verdict)} dot={false} />
        {review.needsAttention && <span className="text-rose-600">检出校验缺口，原「通过」结论已修正</span>}
        <span className="font-normal text-ink-400">{review.reviewer}</span>
      </div>
      <div className="space-y-0.5">
        {review.checkpoints.map((cp, i) => (
          <div key={i} className="flex items-center gap-2 text-[10px]">
            <span className={cp.status === "通过" ? "text-emerald-600" : cp.status === "失败" || cp.status === "未执行" ? "text-rose-600" : "text-ink-400"}>
              {cp.status === "通过" ? "✓" : cp.status === "失败" || cp.status === "未执行" ? "✗" : "·"}
            </span>
            <span className="w-16 shrink-0 text-ink-500">{cp.layer}</span>
            <span className="font-medium text-ink-700">{cp.status}</span>
            <span className="break-all text-ink-500">{cp.note}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

type FormState = {
  title: string; module: string; type: string; priority: string; status: string; version: string;
  precondition: string; steps: string; expected: string; expectedNote: string;
  caseType: "api" | "functional"; relatedApi: string; testData: string; dbCheck: string; designMethod: string;
};

const toForm = (c: TestCase): FormState => ({
  title: c.title, module: c.module, type: c.type, priority: c.priority, status: c.status, version: c.version,
  precondition: c.precondition, steps: c.steps.join("\n"), expected: c.expected, expectedNote: "",
  caseType: caseTypeOf(c), relatedApi: c.relatedApi ?? "", testData: c.testData ?? "",
  dbCheck: c.dbCheck ?? "", designMethod: c.designMethod ?? "",
});

export function CaseDetail() {
  const { pid = "ecommerce", caseId = "" } = useParams<{ pid: string; caseId: string }>();
  const navigate = useNavigate();
  const { toast, projectRole, isAdmin } = useApp();
  const { data: case_, setData } = useAsync<TestCase | null>(
    async () => (await testcasesApi.list()).find((c) => c.id === caseId) ?? null,
    [caseId], null);
  // 关联缺陷（地基二）：按用例 ID 查询
  const { data: defects } = useAsync(() => defectsApi.list({ caseId }), [caseId], [] as Defect[]);
  // 执行器清单 + 项目平台探测（数据驱动，不再写死 Playwright）
  const { data: execInfo } = useAsync(() => apiTestApi.executors().catch(() => null), [pid], null as ExecutorInfo | null);
  const { data: devices } = useAsync(() => appAutoApi.devices().catch(() => []), [pid], [] as Device[]);
  const [editing, setEditing] = useState(false);
  const [form, setForm] = useState<FormState | null>(null);

  // 运行状态（API / 人工）
  const [report, setReport] = useState<CaseRunReport | null>(null);
  const [platformLogs, setPlatformLogs] = useState<string[]>([]);
  const [logLoading, setLogLoading] = useState(false);

  /** 失败时附加平台侧后台日志（排障附件） */
  const loadPlatformLogs = async () => {
    setLogLoading(true);
    try {
      const r = await apiTestApi.logTail(60);
      setPlatformLogs(r.lines);
    } catch {
      setPlatformLogs(["（平台日志读取失败）"]);
    } finally {
      setLogLoading(false);
    }
  };
  const [running, setRunning] = useState(false);
  const [force, setForce] = useState(false);
  const [manualVerdict, setManualVerdict] = useState<"通过" | "失败" | "阻塞" | null>(null);
  const [manualNote, setManualNote] = useState("");
  const [checkedSteps, setCheckedSteps] = useState<Record<number, boolean>>({});
  const [uiReport, setUiReport] = useState<UiRunOneResult | null>(null);
  const [uiBusy, setUiBusy] = useState(false);
  const [uiForce, setUiForce] = useState(false);
  const [uiShotOpen, setUiShotOpen] = useState(false);
  const [lastRunShotOpen, setLastRunShotOpen] = useState(false);
  const [transiting, setTransiting] = useState(false);
  // App 执行器（Maestro）：草稿预览 + 真机执行；环境缺失时如实展示，不伪造
  const [executorKey, setExecutorKey] = useState<string | null>(null);
  const [appResult, setAppResult] = useState<AppCaseRunResult | null>(null);
  const [appBusy, setAppBusy] = useState(false);
  const [appDeviceId, setAppDeviceId] = useState("");
  const [appPreviewOpen, setAppPreviewOpen] = useState(false);

  if (!case_) return <Card><div className="py-16 text-center text-xs text-ink-400">用例不存在或已删除</div></Card>;
  const c = case_;
  const isApi = caseTypeOf(c) === "api";
  const isDelete = !!report?.request?.method?.startsWith("DELETE");
  // 当前执行器：用户选择优先，否则按项目平台 + 用例类型推荐
  const activeKey = executorKey ?? pickExecutorKey(execInfo, c);
  const activeExec = execInfo?.items.find((p) => p.key === activeKey);
  const isAppExec = activeKey === "app";
  const appEnv = activeExec?.environment;
  const selectedAppDevice = devices.find((d) => d.id === appDeviceId);
  const appDeviceKind = selectedAppDevice?.kind ?? "真机";

  const startEdit = () => { setForm(toForm(c)); setEditing(true); };

  const save = async () => {
    if (!form) return;
    const expectedChanged = form.expected.trim() !== c.expected.trim();
    try {
      const updated = await testcasesApi.update(c.id, {
        title: form.title, module: form.module, type: form.type,
        priority: form.priority as TestCase["priority"], status: form.status, version: form.version,
        precondition: form.precondition,
        steps: form.steps.split("\n").map((s) => s.trim()).filter(Boolean),
        expected: form.expected,
        expectedNote: expectedChanged ? form.expectedNote.trim() || undefined : undefined,
        caseType: form.caseType,
        relatedApi: form.relatedApi, testData: form.testData,
        dbCheck: form.dbCheck, designMethod: form.designMethod,
      });
      setData(updated);
      setEditing(false);
      toast(expectedChanged ? "用例已保存，预期修正已沉淀为经验，后续生成用例会参考" : "用例已保存");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };

  /** 状态直转：提交评审 / 通过 / 驳回 */
  const transition = async (to: string) => {
    setTransiting(true);
    try {
      const r = await testcasesApi.transition(c.id, to);
      setData({ ...c, status: r.status });
      toast(r.status === "待评审" ? "已提交评审" : r.status === "通过" ? "评审已通过" : "已驳回");
    } catch (e) {
      toast(e instanceof Error ? e.message : "操作失败");
    } finally {
      setTransiting(false);
    }
  };

  const run = async () => {
    setRunning(true);
    try {
      const r = await testcasesApi.run(c.id, {
        force: isApi ? force : undefined,
        manualVerdict: !isApi ? (manualVerdict ?? undefined) : undefined,
        manualNote: !isApi ? manualNote : undefined,
      });
      setReport(r);
      if (r.lastRun) setData({ ...c, lastRun: r.lastRun });
      if (isApi) toast(`运行完成：${r.verdict}`);
      else if (manualVerdict) toast("执行结果已记录");
    } catch (e) {
      toast(e instanceof Error ? e.message : "运行失败");
    } finally {
      setRunning(false);
    }
  };

  /** 功能测试用例：编译为 Playwright 脚本并用共享浏览器池真实执行（步骤间 300ms） */
  /** 单条用例真实执行：把这条用例的步骤编译成关键字脚本，用真实浏览器跑一遍 */
  const runUi = async () => {
    setUiBusy(true);
    setUiReport(null);
    try {
      const r = await webuiApi.runOne({ caseId: c.id, delayMs: 300, force: uiForce });
      setUiReport(r);
      setData({ ...c, lastRun: { at: new Date().toLocaleString("zh-CN", { hour12: false }).slice(0, 16), mode: "ui", verdict: r.verdict } });
      toast(`Playwright 执行完成：${r.verdict} · 步骤 ${r.steps.filter((s) => s.status === "passed").length}/${r.steps.length} · 断言 ${r.assertionsPassed}/${r.assertions}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "UI 自动化执行失败");
    } finally {
      setUiBusy(false);
    }
  };

  /** App 用例：默认生成 Maestro 草稿预览；环境齐备时可发起真机/模拟器执行 */
  const runApp = async (executeOnDevice: boolean) => {
    setAppBusy(true);
    try {
      const r = await appAutoApi.runCase(c.id, {
        executeOnDevice,
        deviceId: appDeviceId || undefined,
        delayMs: 300,
      });
      setAppResult(r);
      if (r.preview) setAppPreviewOpen(true);
      if (executeOnDevice && r.verdict !== "无法执行") {
        setData({ ...c, lastRun: {
          at: new Date().toLocaleString("zh-CN", { hour12: false }).slice(0, 16),
          mode: "ui", verdict: r.verdict, executor: "Maestro",
        } });
        toast(`Maestro 执行完成：${r.verdict}`);
      } else if (executeOnDevice) {
        toast(`无法执行：${r.detail ?? "环境未就绪"}`);
      } else {
        toast(`已生成 Maestro 草稿：${r.preview?.irSteps?.length ?? 0} 步`);
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "App 执行失败");
    } finally {
      setAppBusy(false);
    }
  };

  const info = (label: string, node: React.ReactNode) => (
    <div>
      <dt className="text-[11px] text-ink-500">{label}</dt>
      <dd className="mt-1 text-[12px] font-medium text-ink-800">{node}</dd>
    </div>
  );

  return (
    <div className="grid gap-4 xl:grid-cols-[300px_minmax(0,1fr)]">
      {/* 左：用例信息 */}
      <Card className="h-fit" title="用例信息" extra={
        editing
          ? <Btn size="sm" onClick={save}>保存</Btn>
          : <Btn v="secondary" size="sm" onClick={startEdit}>编辑</Btn>
      }>
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-[11px] text-ink-400">{c.id}</span>
          <Tag t={CASE_TYPE_CN[isApi ? "api" : "functional"]} c={isApi ? "blue" : "gray"} dot={false} />
          {c.lastRun && <Tag t={c.lastRun.verdict} c={verdictTone(c.lastRun.verdict)} dot={false} />}
        </div>
        {editing && form ? (
          <Field label="标题" className="mt-2"><Input className="w-full" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></Field>
        ) : (
          <h2 className="mt-2 text-[16px] font-semibold leading-7 tracking-[-0.02em] text-ink-900">{c.title}</h2>
        )}

        {editing && form ? (
          <div className="mt-3 space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <Field label="模块"><Input className="w-full" value={form.module} onChange={(e) => setForm({ ...form, module: e.target.value })} /></Field>
              <Field label="用例类型"><Select opts={["正向", "边界", "异常", "安全"]} className="w-full" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })} /></Field>
              <Field label="优先级"><Select opts={["P0", "P1", "P2"]} className="w-full" value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} /></Field>
              <Field label="状态" hint="状态由外层评审操作流转，不在此编辑">
                <div className="pt-1.5"><Tag t={c.status} dot={false} /></div>
              </Field>
              <Field label="测试类型" hint="决定能否自动运行">
                <Select opts={["API 测试", "功能测试"]} className="w-full"
                  value={CASE_TYPE_CN[form.caseType]}
                  onChange={(e) => setForm({ ...form, caseType: e.target.value === "API 测试" ? "api" : "functional" })} />
              </Field>
              <Field label="版本"><Input className="w-full" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} /></Field>
            </div>
            <Field label="被测接口" hint="格式：METHOD /path，如 POST /admin/permissions">
              <Input className="w-full font-mono text-[11px]" value={form.relatedApi} onChange={(e) => setForm({ ...form, relatedApi: e.target.value })} />
            </Field>
            <Field label="设计方法"><Input className="w-full" value={form.designMethod} onChange={(e) => setForm({ ...form, designMethod: e.target.value })} /></Field>
            <Field label="预期结果" hint="可手动修正 AI 生成的预期；支持 HTTP 500 / 业务码为 50000 等精确写法">
              <Textarea className="h-20 w-full" value={form.expected} onChange={(e) => setForm({ ...form, expected: e.target.value })} />
            </Field>
            {form.expected.trim() !== c.expected.trim() && (
              <>
                <Field label="修正说明" hint="可选。说明为什么原预期不对，会随修正一起沉淀为经验">
                  <Input className="w-full text-[11px]" placeholder="例如：该接口对缺失必填参数的实际契约就是返回 500"
                    value={form.expectedNote} onChange={(e) => setForm({ ...form, expectedNote: e.target.value })} />
                </Field>
                <div className="rounded-md border border-brand-100 bg-brand-50/60 px-2.5 py-2 text-[10px] leading-4 text-brand-700">
                  保存后本次「原预期 → 新预期」会沉淀为项目经验；同接口后续生成的用例会自动采用修正后的预期。
                </div>
              </>
            )}
            <Field label="测试数据"><Textarea className="h-16 w-full" value={form.testData} onChange={(e) => setForm({ ...form, testData: e.target.value })} /></Field>
            <Field label="数据库校验点"><Textarea className="h-16 w-full" value={form.dbCheck} onChange={(e) => setForm({ ...form, dbCheck: e.target.value })} /></Field>
          </div>
        ) : (
          <dl className="mt-4 grid grid-cols-2 gap-x-4 gap-y-3 border-t border-ink-100 pt-4">
            {info("优先级", <Tag t={c.priority} c={c.priority === "P0" ? "red" : "amber"} />)}
            {info("状态", <span className="inline-flex flex-wrap items-center gap-1.5">
              <Tag t={c.status} c={c.status === "通过" ? "green" : c.status === "失败" ? "red" : "amber"} />
              {c.autoReviewed && <Tag t="自动评审通过" c="green" dot={false} />}
            </span>)}
            {c.reviewNote && info("评审说明", <span className="text-[11px] leading-5 text-ink-500">{c.reviewNote}</span>)}
            {info("用例类型", c.type)}
            {info("版本", <span className="font-mono">{c.version}</span>)}
            {info("来源", c.source)}
            {info("负责人", c.owner)}
            {info("更新时间", <span className="font-mono text-[11px]">{c.updatedAt}</span>)}
            {c.designMethod && info("设计方法", c.designMethod)}
          </dl>
        )}

        {/* 状态直转（一键操作，不走编辑表单）：提交评审 / 通过 / 驳回 */}
        {!editing && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-ink-100 pt-3">
            {(c.status === "草稿" || c.status === "失败") && (
              <Btn size="sm" className="flex-1" loading={transiting}
                onClick={() => void transition("待评审")}>提交评审</Btn>
            )}
            {c.status === "待评审" && (isAdmin || projectRole === "评审者" || projectRole === "管理员") && (
              <>
                <Btn size="sm" className="flex-1" loading={transiting}
                  onClick={() => void transition("通过")}>评审通过</Btn>
                <Btn v="danger" size="sm" className="flex-1" loading={transiting}
                  onClick={() => void transition("驳回")}>驳回</Btn>
              </>
            )}
            {c.status === "待评审" && !(isAdmin || projectRole === "评审者" || projectRole === "管理员") && (
              <span className="text-[10px] text-ink-400">等待评审者处理</span>
            )}
            {c.status === "通过" && (
              <span className="text-[10px] text-emerald-600">评审已通过，用例生效</span>
            )}
          </div>
        )}

        {!editing && (
          <div className="mt-4 space-y-2 border-t border-ink-100 pt-4">
            <div className="text-[11px] font-medium text-ink-500">被测接口</div>
            {c.relatedApi
              ? <code className="block rounded-md bg-ink-50 px-2.5 py-1.5 font-mono text-[11px] text-brand-700">{c.relatedApi}</code>
              : <div className="text-[11px] text-ink-400">功能测试用例，无被测接口</div>}
            {c.requirementId && (
              <button onClick={() => navigate(`/project/${pid}/requirements/${c.requirementId}`)}
                className="inline-flex items-center gap-1 text-[11px] font-medium text-brand-600 hover:text-brand-700">
                归属需求 {c.requirementId} <Icon name="arrow-right" size={12} />
              </button>
            )}
            {(c.relatedRequirementIds ?? []).length > 0 && (
              <div className="text-[11px] text-ink-500">
                关联需求：
                {(c.relatedRequirementIds ?? []).map((rid, i) => (
                  <span key={rid}>
                    {i > 0 && "、"}
                    <button onClick={() => navigate(`/project/${pid}/requirements/${rid}`)} className="text-brand-600 hover:text-brand-700">{rid}</button>
                  </span>
                ))}
              </div>
            )}
            {/* 关联缺陷（地基二）：执行失败自动提单并回链用例 */}
            {defects.length > 0 && (
              <div className="text-[11px] text-ink-500">
                关联缺陷：
                {defects.map((d) => (
                  <button key={d.id} onClick={() => navigate(`/project/${pid}/tasks/defects`)}
                    className="mr-2 inline-flex items-center gap-1 text-brand-600 hover:text-brand-700">
                    <Tag t={`${d.id} ${d.status}`} c={d.status === "已关闭" ? "green" : d.severity === "P0" || d.severity === "P1" ? "red" : "amber"} dot={false} />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {editing && <Btn v="ghost" size="sm" className="mt-3 w-full" onClick={() => setEditing(false)}>取消编辑</Btn>}
      </Card>

      {/* 右：执行与内容 */}
      <div className="space-y-4">
        {/* 运行面板 */}
        <Card title="执行" extra={
          isApi && c.lastRun
            ? <span className="text-[10px] text-ink-400">最近：{c.lastRun.verdict} · {c.lastRun.at}</span>
            : !isApi && c.lastRun
              ? <span className="text-[10px] text-ink-400">{c.lastRun.mode === "ui" ? "最近 UI 自动：" : "最近人工："}{c.lastRun.verdict} · {c.lastRun.at}{c.lastRun.executor ? ` · ${c.lastRun.executor}` : ""}</span>
              : undefined
        }>
          {isApi ? (
            <div className="space-y-3 text-xs">
              <p className="text-[11px] leading-5 text-ink-500">
                点击运行将按被测接口契约自动构造请求与测试数据，打到真实后端执行，并按预期（HTTP 状态 / 业务码）自动判定。
                管理端与 C 端身份自动切换；删除类接口需勾选强制执行。
              </p>
              <div className="flex flex-wrap items-center gap-3">
                <Btn size="sm" onClick={run} disabled={running}>{running ? "运行中…" : isDelete && report ? "强制执行" : "运行"}</Btn>
                {isDelete && (
                  <label className="flex items-center gap-1.5 text-[11px] text-ink-600">
                    <input type="checkbox" checked={force} onChange={(e) => setForce(e.target.checked)} />
                    强制执行删除（会真实删除演示库数据，不可恢复）
                  </label>
                )}
              </div>
              {/* 最近一次执行（持久化在用例上的验证数据，无需重跑即可查看） */}
              {!report && c.lastRun && (
                <div className="space-y-2 rounded-lg border border-line px-3 py-2.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-[10px] font-semibold text-ink-500">最近一次执行</span>
                    <Tag t={c.lastRun.verdict} c={verdictTone(c.lastRun.verdict)} dot={false} />
                    <span className="text-[10px] text-ink-400">{c.lastRun.at}</span>
                    {c.lastRun.traceId && <span className="font-mono text-[10px] text-ink-400">traceId {c.lastRun.traceId}</span>}
                    {c.lastRun.elapsedMs ? <span className="text-[10px] text-ink-400">{c.lastRun.elapsedMs}ms</span> : null}
                    {c.lastRun.http ? <span className="text-[10px] text-ink-400">HTTP {c.lastRun.http}</span> : null}
                  </div>
                  <RunReviewCard review={c.lastRun.review} />
                  {(c.lastRun.assertions?.length ?? 0) > 0 && (
                    <div className="space-y-0.5">
                      <div className="text-[10px] font-medium text-ink-500">
                        校验点（{c.lastRun.assertions!.filter((a) => a.pass).length}/{c.lastRun.assertions!.length} 通过）
                      </div>
                      {c.lastRun.assertions!.map((a, i) => (
                        <div key={i} className="flex items-center gap-2 font-mono text-[10px]">
                          <span className={a.pass ? "text-emerald-600" : "text-rose-600"}>{a.pass ? "✓" : "✗"}</span>
                          <span className="w-20 shrink-0 text-ink-400">{a.type}</span>
                          <span className="text-ink-600">{a.expression !== "-" ? `${a.expression} ` : ""}期望 {a.expected}</span>
                          {!a.pass && <span className="text-rose-600">实际 {a.actual}</span>}
                        </div>
                      ))}
                    </div>
                  )}
                  {/* 请求与返回（持久化快照，已脱敏） */}
                  {(c.lastRun.request || c.lastRun.response) && (
                    <div className="grid gap-2 md:grid-cols-2">
                      {c.lastRun.request && (
                        <div className="rounded-lg border border-line px-3 py-2">
                          <div className="mb-1 text-[10px] font-semibold text-ink-500">请求</div>
                          <code className="block break-all font-mono text-[11px] text-ink-800">
                            {c.lastRun.request.method} {c.lastRun.request.path}
                          </code>
                          {c.lastRun.request.body != null && (
                            <pre className="mt-1 max-h-28 overflow-auto rounded bg-ink-50 p-2 font-mono text-[10px] whitespace-pre-wrap">
                              {JSON.stringify(c.lastRun.request.body, null, 2)}
                            </pre>
                          )}
                          {c.lastRun.request.headers && Object.values(c.lastRun.request.headers).some(Boolean) && (
                            <div className="mt-1 font-mono text-[10px] text-ink-400">
                              {Object.entries(c.lastRun.request.headers).filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join(" · ")}
                            </div>
                          )}
                        </div>
                      )}
                      {c.lastRun.response && (
                        <div className="rounded-lg border border-line px-3 py-2">
                          <div className="mb-1 text-[10px] font-semibold text-ink-500">返回结果</div>
                          <div className="flex gap-3 font-mono text-[11px] text-ink-800">
                            <span>HTTP {c.lastRun.response.http}</span>
                            <span>code={c.lastRun.response.code ?? "—"}</span>
                          </div>
                          {c.lastRun.response.msg && <div className="text-[10px] text-ink-500">{c.lastRun.response.msg}</div>}
                          {c.lastRun.response.body && (
                            <pre className="mt-1 max-h-28 overflow-auto rounded bg-ink-50 p-2 font-mono text-[10px] whitespace-pre-wrap">
                              {c.lastRun.response.body}
                            </pre>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                  {/* DB 校验：SQL + 真实返回行列 */}
                  {c.lastRun.dbResult && (
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1 flex items-center gap-2 text-[10px] font-semibold text-ink-500">
                        DB 校验
                        <Tag t={c.lastRun.dbResult.ok ? "查询成功" : "查询失败"} c={c.lastRun.dbResult.ok ? "green" : "red"} dot={false} />
                        <span className="font-normal text-ink-400">{c.lastRun.dbResult.rowCount} 行</span>
                      </div>
                      <code className="block break-all rounded bg-ink-50 px-2 py-1 font-mono text-[10px] text-ink-700">
                        {c.lastRun.dbResult.sql}
                      </code>
                      {c.lastRun.dbResult.error
                        ? <div className="mt-1 text-[10px] text-rose-600">{c.lastRun.dbResult.error}</div>
                        : c.lastRun.dbResult.rows.length > 0 && (
                          <div className="mt-1 overflow-auto">
                            <table className="w-full text-[10px]">
                              <thead>
                                <tr className="bg-ink-50 text-ink-500">
                                  {c.lastRun.dbResult.columns.map((col) => <th key={col} className="px-2 py-1 text-left font-medium">{col}</th>)}
                                </tr>
                              </thead>
                              <tbody>
                                {c.lastRun.dbResult.rows.slice(0, 5).map((row, ri) => (
                                  <tr key={ri} className="border-t border-ink-100">
                                    {row.map((cell, ci) => <td key={ci} className="px-2 py-1 font-mono text-ink-700">{cell ?? "NULL"}</td>)}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      {c.lastRun.dbResult.lookup?.ok && (
                        <div className="mt-1.5 border-t border-ink-100 pt-1.5">
                          <div className="text-[10px] font-medium text-ink-500">按返回 id 回查（证明本次写入）</div>
                          <code className="mt-0.5 block break-all font-mono text-[10px] text-ink-600">{c.lastRun.dbResult.lookup.sql}</code>
                          {c.lastRun.dbResult.lookup.rows.length > 0 && (
                            <table className="mt-1 w-full text-[10px]">
                              <thead>
                                <tr className="bg-ink-50 text-ink-500">
                                  {c.lastRun.dbResult.lookup.columns.map((col) => <th key={col} className="px-2 py-1 text-left font-medium">{col}</th>)}
                                </tr>
                              </thead>
                              <tbody>
                                {c.lastRun.dbResult.lookup.rows.slice(0, 2).map((row, ri) => (
                                  <tr key={ri} className="border-t border-ink-100">
                                    {row.map((cell, ci) => <td key={ci} className="px-2 py-1 font-mono text-ink-700">{cell ?? "NULL"}</td>)}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          )}
                        </div>
                      )}
                    </div>
                  )}
                  {(c.lastRun.execLog?.length ?? 0) > 0 && (
                    <pre className="max-h-24 overflow-auto whitespace-pre-wrap rounded bg-ink-50 p-2 font-mono text-[10px] leading-4 text-ink-600">
                      {c.lastRun.execLog!.join("\n")}
                    </pre>
                  )}
                  {c.lastRun.detail && <div className="text-[10px] text-rose-600">{c.lastRun.detail}</div>}
                </div>
              )}
              {report && (
                <div className="space-y-2">
                  <div className="flex items-center gap-2">
                    <span className="text-ink-500">判定</span>
                    <Tag t={report.verdict ?? "—"} c={verdictTone(report.verdict)} dot={false} />
                    <span className="text-[11px] text-ink-500">{report.detail}</span>
                  </div>
                  <RunReviewCard review={report.review} />
                  <div className="grid gap-2 md:grid-cols-2">
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1 text-[10px] font-semibold text-ink-500">请求</div>
                      <code className="font-mono text-[11px] break-all">{report.request?.method} {report.request?.path}</code>
                      {report.request?.body != null && (
                        <pre className="mt-1 max-h-24 overflow-auto rounded bg-ink-50 p-2 font-mono text-[10px]">{JSON.stringify(report.request.body)}</pre>
                      )}
                    </div>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1 text-[10px] font-semibold text-ink-500">实际响应</div>
                      <div className="flex gap-3 font-mono text-[11px]">
                        <span>HTTP {report.actual?.http}</span>
                        <span>code={report.actual?.code ?? "—"}</span>
                      </div>
                      <div className="text-[11px] text-ink-500">{report.actual?.msg}</div>
                      {report.actual?.dataPreview && (
                        <pre className="mt-1 max-h-28 overflow-auto rounded bg-ink-50 p-2 font-mono text-[10px] whitespace-pre-wrap">{report.actual.dataPreview}</pre>
                      )}
                    </div>
                  </div>
                  {/* 校验点逐项（断言分层） */}
                  {(report.assertionResults?.length ?? 0) > 0 && (
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1.5 text-[10px] font-semibold text-ink-500">
                        校验点（{report.assertionResults!.filter((a) => a.pass).length}/{report.assertionResults!.length} 通过）
                        {report.traceId && <span className="ml-2 font-mono font-normal text-ink-400">traceId {report.traceId}</span>}
                        {report.elapsedMs ? <span className="ml-2 font-normal text-ink-400">{report.elapsedMs}ms</span> : null}
                      </div>
                      <div className="space-y-0.5">
                        {report.assertionResults!.map((a, i) => (
                          <div key={i} className="flex items-center gap-2 font-mono text-[10px]">
                            <span className={a.pass ? "text-emerald-600" : "text-rose-600"}>{a.pass ? "✓" : "✗"}</span>
                            <span className="w-20 shrink-0 text-ink-400">{a.type}</span>
                            <span className="text-ink-600">{a.expression !== "-" ? `${a.expression} ` : ""}期望 {a.expected}</span>
                            {!a.pass && <span className="text-rose-600">实际 {a.actual}</span>}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                  {/* DB 校验（运行结果） */}
                  {report.dbResult && (
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1 flex items-center gap-2 text-[10px] font-semibold text-ink-500">
                        DB 校验
                        <Tag t={report.dbResult.ok ? "查询成功" : "查询失败"} c={report.dbResult.ok ? "green" : "red"} dot={false} />
                        <span className="font-normal text-ink-400">{report.dbResult.rowCount} 行</span>
                      </div>
                      <code className="block break-all rounded bg-ink-50 px-2 py-1 font-mono text-[10px] text-ink-700">{report.dbResult.sql}</code>
                      {report.dbResult.error
                        ? <div className="mt-1 text-[10px] text-rose-600">{report.dbResult.error}</div>
                        : report.dbResult.rows.length > 0 && (
                          <div className="mt-1 overflow-auto">
                            <table className="w-full text-[10px]">
                              <thead>
                                <tr className="bg-ink-50 text-ink-500">
                                  {report.dbResult.columns.map((col: string) => <th key={col} className="px-2 py-1 text-left font-medium">{col}</th>)}
                                </tr>
                              </thead>
                              <tbody>
                                {report.dbResult.rows.slice(0, 5).map((row: string[], ri: number) => (
                                  <tr key={ri} className="border-t border-ink-100">
                                    {row.map((cell: string | null, ci: number) => <td key={ci} className="px-2 py-1 font-mono text-ink-700">{cell ?? "NULL"}</td>)}
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                    </div>
                  )}
                  {/* 执行日志（脱敏）+ 失败时平台日志 */}
                  {(report.execLog?.length ?? 0) > 0 && (
                    <div className="rounded-lg border border-line px-3 py-2">
                      <div className="mb-1 flex items-center justify-between">
                        <span className="text-[10px] font-semibold text-ink-500">执行日志（脱敏）</span>
                        {report.verdict !== "通过" && (
                          <button onClick={() => void loadPlatformLogs()}
                            className="text-[10px] text-brand-600 hover:text-brand-700">
                            {logLoading ? "加载中…" : "附加平台后台日志"}
                          </button>
                        )}
                      </div>
                      <pre className="max-h-24 overflow-auto whitespace-pre-wrap font-mono text-[10px] leading-4 text-ink-600">
                        {report.execLog!.join("\n")}
                      </pre>
                      {platformLogs.length > 0 && (
                        <pre className="mt-1.5 max-h-32 overflow-auto rounded bg-ink-900 p-2 font-mono text-[10px] leading-4 text-emerald-300">
                          {platformLogs.join("\n")}
                        </pre>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div className="space-y-3 text-xs">
              <div className="rounded-lg border border-brand-100 bg-brand-50/40 px-3 py-2">
                <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-brand-700">
                    {activeExec ? `${activeExec.label} · 单条执行` : "执行器加载中…"}
                  </span>
                  <div className="flex flex-wrap items-center gap-2">
                    <label className="flex items-center gap-1 text-[10px] text-ink-500">
                      执行器
                      <select className="h-7 rounded border border-line bg-white px-1.5 text-[10px] text-ink-700"
                        value={activeKey}
                        onChange={(e) => { setExecutorKey(e.target.value); setUiReport(null); setAppResult(null); }}>
                        {(execInfo?.items ?? []).filter((p) => p.caseTypes.some((t) => t === caseTypeOf(c) || t === "functional")).map((p) => (
                          <option key={p.key} value={p.key} disabled={!p.available}>
                            {p.label}{p.available ? "" : "（环境未就绪）"}
                          </option>
                        ))}
                      </select>
                    </label>
                    {execInfo?.platforms?.length ? (
                      <span className="text-[10px] text-ink-400">项目平台：{execInfo.platforms.join(" / ")}</span>
                    ) : null}
                  </div>
                </div>
                <p className="text-[10px] leading-4 text-ink-500">
                  {activeExec?.desc ?? "按项目探测平台推荐执行器，可手动切换。"}
                  {isAppExec
                    ? " 默认生成 Maestro 脚本草稿；环境齐备时可发起真机/模拟器执行，逐步留存截图与页面层级。"
                    : " 把中文步骤按关键字展开为真实操作，逐步执行并返回状态、断言与截图。"}
                </p>
                {/* App 执行器：环境未就绪如实提示 + 草稿预览入口 */}
                {isAppExec && (
                  <div className="mt-2 space-y-2">
                    {appEnv && !appEnv.ready && (
                      <div className="rounded border border-amber-200 bg-amber-50 px-2 py-1.5 text-[10px] leading-4 text-amber-700">
                        <div>真机执行环境未就绪，缺失项如下：</div>
                        <ul className="mt-1 space-y-0.5">
                          {appEnv.checks.map((c) => (
                            <li key={c.key}>
                              <span className={c.ok ? "text-emerald-700" : "text-amber-700"}>
                                {c.ok ? "已就绪" : "缺失"}
                              </span>
                              <span className="ml-1">{c.label}{c.ok ? "" : `：${c.hint}`}</span>
                            </li>
                          ))}
                        </ul>
                        {!appEnv.checks.some((c) => c.key === "device" || c.key === "node") && (
                          <div className="mt-0.5 text-amber-600">
                            另需已连接的 Android 设备（<code>adb devices</code> 可见）；草稿预览不受影响。
                          </div>
                        )}
                        <div className="mt-0.5 text-amber-600">补齐依赖后重新打开本页即可执行。</div>
                      </div>
                    )}
                    <div className="flex flex-wrap items-center gap-2">
                      <Btn v="secondary" size="sm" onClick={() => void runApp(false)} disabled={appBusy}>
                        {appBusy ? "生成中…" : "生成 Maestro 草稿"}
                      </Btn>
                      <select className="h-8 rounded border border-line bg-white px-2 text-[10px] text-ink-700"
                        value={appDeviceId} onChange={(e) => setAppDeviceId(e.target.value)}>
                        <option value="">默认设备（真机/已配置模拟器）</option>
                        {(["真机", "模拟器", "云测机器"] as const).map((kind) => {
                          const group = devices.filter((d) => (d.kind ?? "真机") === kind);
                          return group.length ? (
                            <optgroup key={kind} label={kind}>
                              {group.map((d) => (
                                <option key={d.id} value={d.id}>
                                  {d.name} · {d.os}{d.status === "在线" ? "" : "（离线）"}
                                </option>
                              ))}
                            </optgroup>
                          ) : null;
                        })}
                      </select>
                      <Btn size="sm" onClick={() => void runApp(true)} disabled={appBusy || !appEnv?.ready}>
                        {appBusy ? "执行中…" : appDeviceKind === "真机" ? "真机执行" : "设备执行"}
                      </Btn>
                      {selectedAppDevice && appDeviceKind !== "真机" && (
                        <span className="w-full text-[10px] leading-4 text-amber-700">
                          {appDeviceKind}：{selectedAppDevice.remark || "请确认设备/服务端已就绪"}；未就绪时不会伪造通过
                        </span>
                      )}
                      {appResult && (
                        <Tag t={appResult.verdict} dot={false}
                          c={appResult.verdict === "通过" ? "green" : appResult.verdict === "失败" ? "red" : appResult.verdict === "草稿" ? "blue" : "amber"} />
                      )}
                      {appResult?.preview && (
                        <button type="button" className="text-[10px] text-brand-600 underline" onClick={() => setAppPreviewOpen(true)}>
                          查看草稿（{appResult.preview.irSteps.length} 步）
                        </button>
                      )}
                    </div>
                    {appResult && appResult.verdict !== "草稿" && appResult.steps && appResult.steps.length > 0 && (
                      <div className="overflow-hidden rounded border border-line bg-white">
                        {appResult.steps.map((s) => (
                          <div key={s.index} className="flex items-start gap-2 border-b border-line/60 px-2 py-1 text-[10px] last:border-0">
                            <span className="w-4 shrink-0 font-mono text-ink-400">{s.index}</span>
                            <span className="min-w-0 flex-1">
                              <span className="block truncate text-ink-800">{s.raw ?? s.name}</span>
                              {(s.detail ?? s.note) && <span className="text-ink-400">{s.detail ?? s.note}</span>}
                            </span>
                            <span className={s.status === "通过" ? "text-green-600" : s.status === "失败" ? "text-red-600" : "text-amber-600"}>{s.status}</span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {/* Web UI 执行器：保留原有真实执行入口 */}
                {!isAppExec && (
                  <>
                    <label className="mt-2 flex items-center gap-1.5 text-[10px] text-ink-600">
                      <input type="checkbox" className="accent-brand-600" checked={uiForce} onChange={(e) => setUiForce(e.target.checked)} />
                      允许真实写操作（下单/支付）
                    </label>
                    <Btn v="secondary" size="sm" onClick={runUi} disabled={uiBusy}>
                      {uiBusy ? "执行中…" : "运行这条用例的 UI 步骤"}
                    </Btn>
                    {uiBusy && <div className="mt-2 text-[10px] text-ink-500">真实浏览器执行中，通常 5~15 秒…</div>}
                  </>
                )}
                {uiReport && (
                  <div className="mt-2 space-y-2 rounded bg-white px-2 py-2">
                    <div className="flex flex-wrap items-center gap-2 text-[11px]">
                      <span className="text-ink-500">判定</span>
                      <Tag t={uiReport.verdict} dot={false}
                        c={uiReport.verdict === "通过" ? "green" : uiReport.verdict === "失败" ? "red" : "amber"} />
                      <span className="text-ink-500">步骤 {uiReport.steps.filter((s) => s.status === "passed").length}/{uiReport.steps.length}</span>
                      <span className="text-ink-500">断言 {uiReport.assertionsPassed}/{uiReport.assertions}</span>
                      <span className="text-ink-500">耗时 {(uiReport.durationMs / 1000).toFixed(1)}s</span>
                      <span className="text-ink-500">PO {uiReport.pageObject || "—"}</span>
                    </div>
                    <div className="overflow-hidden rounded border border-line">
                      {uiReport.steps.map((s) => (
                        <div key={s.index} className="flex items-start gap-2 border-b border-line/60 px-2 py-1 text-[10px] last:border-0">
                          <span className="w-4 shrink-0 font-mono text-ink-400">{s.index}</span>
                          <span className="min-w-0 flex-1">
                            <span className={s.status === "failed" ? "block truncate text-red-700" : "block truncate text-ink-800"}>{s.raw}</span>
                            {s.detail && (
                              <span className={s.status === "failed" ? "text-red-600" : "text-ink-400"}>{s.detail}</span>
                            )}
                          </span>
                          <span className="shrink-0 font-mono text-ink-400">{s.keyword}</span>
                          <span className={s.status === "passed" ? "shrink-0 text-green-600" : s.status === "failed" ? "shrink-0 text-red-600" : "shrink-0 text-amber-600"}>
                            {s.status === "passed" ? "通过" : s.status === "failed" ? "失败" : "待补全"}
                          </span>
                        </div>
                      ))}
                    </div>
                    <div className="flex flex-wrap items-center gap-3 text-[10px] text-ink-500">
                      <span>最终页面：<span className="break-all font-mono text-brand-600">{uiReport.finalUrl || "—"}</span></span>
                      {uiReport.orderNo && <span className="text-green-700">真实订单号 {uiReport.orderNo}</span>}
                      {uiReport.stepShots.length > 0 && (
                        <button type="button" className="text-brand-600 underline" onClick={() => setUiShotOpen(true)}>
                          查看执行截图（{uiReport.stepShots.length} 张）
                        </button>
                      )}
                      {uiReport.videoUrl && (
                        <a className="text-brand-600 underline" href={uiReport.videoUrl} target="_blank" rel="noreferrer">执行视频</a>
                      )}
                    </div>
                  </div>
                )}
              </div>
              {/* 最近一次 Web 自动执行（持久化证据：步骤/断言/截图/视频，无需重跑） */}
              {!uiReport && c.lastRun?.mode === "ui" && (
                <div className="mt-2 space-y-2 rounded bg-white px-2 py-2">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <span className="font-semibold text-ink-500">最近一次 Web 执行</span>
                    <Tag t={c.lastRun.verdict} dot={false}
                      c={c.lastRun.verdict === "通过" ? "green" : c.lastRun.verdict === "失败" ? "red" : "amber"} />
                    <span className="text-ink-500">步骤 {(c.lastRun.steps ?? []).filter((x) => x.status === "passed").length}/{(c.lastRun.steps ?? []).length}</span>
                    <span className="text-ink-500">断言 {c.lastRun.assertionsPassed ?? 0}/{c.lastRun.uiAssertionCount ?? 0}</span>
                    {c.lastRun.durationMs ? <span className="text-ink-500">耗时 {(c.lastRun.durationMs / 1000).toFixed(1)}s</span> : null}
                    <span className="text-[10px] text-ink-400">{c.lastRun.at}</span>
                  </div>
                  {c.lastRun.pageObject && <div className="font-mono text-[10px] text-ink-400">Page Object：{c.lastRun.pageObject}</div>}
                  {c.lastRun.finalUrl && <div className="break-all font-mono text-[10px] text-ink-400">最终页面：{c.lastRun.finalUrl}</div>}
                  <div className="max-h-40 space-y-0.5 overflow-auto">
                    {(c.lastRun.steps ?? []).map((st, i) => (
                      <div key={i} className="flex items-center gap-2 text-[11px]">
                        <span className={st.status === "passed" ? "text-emerald-600" : st.status === "failed" ? "text-rose-600" : "text-amber-600"}>
                          {st.status === "passed" ? "✓" : st.status === "failed" ? "✗" : "·"}
                        </span>
                        <span className="min-w-0 flex-1 truncate text-ink-700" title={st.raw}>{st.raw}</span>
                        {st.detail && <span className="shrink-0 text-[10px] text-ink-400">{st.detail}</span>}
                      </div>
                    ))}
                  </div>
                  {((c.lastRun.stepShots ?? []).length > 0 || c.lastRun.videoUrl) && (
                    <button type="button" onClick={() => setLastRunShotOpen(true)}
                      className="text-[10px] text-brand-600 underline decoration-dotted">
                      查看执行截图与视频（{(c.lastRun.stepShots ?? []).length} 张{c.lastRun.videoUrl ? " + 视频" : ""}）
                    </button>
                  )}
                </div>
              )}
              <p className="text-[11px] leading-5 text-ink-500">功能测试用例：请按步骤在系统页面上人工操作，逐项确认后记录执行结论。</p>
              <ol className="space-y-1.5">
                {c.steps.map((s, i) => (
                  <li key={i} className="flex items-center gap-2 rounded border border-line px-3 py-1.5">
                    <label className="flex flex-1 items-center gap-2">
                      <input type="checkbox" checked={!!checkedSteps[i]} onChange={(e) => setCheckedSteps({ ...checkedSteps, [i]: e.target.checked })} />
                      <span className="min-w-0 flex-1">{s}</span>
                    </label>
                    <span className="font-mono text-[10px] text-ink-400">步骤 {i + 1}</span>
                  </li>
                ))}
              </ol>
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-[11px] text-ink-500">执行结论</span>
                {(["通过", "失败", "阻塞"] as const).map((v) => (
                  <button key={v} type="button" onClick={() => setManualVerdict(v)}
                    className={`rounded-md border px-3 py-1.5 text-[11px] ${manualVerdict === v ? "border-brand-500 bg-brand-50 text-brand-700" : "border-line text-ink-600 hover:bg-ink-50"}`}>
                    {v}
                  </button>
                ))}
                <Input className="h-8 w-56 text-[11px]" placeholder="备注（失败/阻塞原因）" value={manualNote} onChange={(e) => setManualNote(e.target.value)} />
                <Btn size="sm" onClick={run} disabled={running || !manualVerdict}>{running ? "保存中…" : "记录结果"}</Btn>
              </div>
              {report?.lastRun && (
                <div className="text-[11px] text-ink-500">
                  已记录：{report.lastRun.verdict} · {report.lastRun.at}{report.lastRun.executor ? ` · ${report.lastRun.executor}` : ""}
                  {report.lastRun.note ? ` · ${report.lastRun.note}` : ""}
                </div>
              )}
            </div>
          )}
        </Card>

        {/* 测试内容 */}
        <Card title="测试内容">
          <div className="space-y-3 text-xs">
            <div><div className="mb-1 text-[11px] text-ink-500">前置条件</div><div>{c.precondition || "无"}</div></div>
            {c.testData && <div><div className="mb-1 text-[11px] text-ink-500">测试数据</div><div className="whitespace-pre-wrap">{c.testData}</div></div>}
            <div>
              <div className="mb-1 text-[11px] text-ink-500">测试步骤</div>
              <ol className="list-decimal space-y-1 pl-4">{c.steps.map((s, i) => <li key={i}>{s}</li>)}</ol>
            </div>
            <div>
              <div className="mb-1 flex items-center gap-2 text-[11px] text-ink-500">
                <span>预期结果</span>
                <button type="button" className="text-brand-600 underline decoration-dotted" onClick={startEdit}
                  title="手动修正预期；保存后会沉淀为生成经验">编辑</button>
              </div>
              <div>{c.expected}</div>
            </div>
            {c.dbCheck && (
              <div className="rounded-lg border border-brand-100 bg-brand-50/50 px-3 py-2">
                <div className="mb-1 text-[11px] font-semibold text-brand-700">数据库校验点</div>
                <div className="font-mono text-[11px] text-brand-800">{c.dbCheck}</div>
              </div>
            )}
          </div>
        </Card>

        <div>
          <Btn v="ghost" size="sm" onClick={() => navigate(`/project/${pid}/testcases`)}>
            ← 返回用例列表
          </Btn>
        </div>
      </div>

      <Modal open={uiShotOpen} title={`执行截图 · ${c.id}（${uiReport?.stepShots.length ?? 0} 张）`} width="max-w-5xl" onClose={() => setUiShotOpen(false)}
        footer={<Btn v="ghost" onClick={() => setUiShotOpen(false)}>关闭</Btn>}>
        <StepShotsGallery
          shots={uiReport?.stepShots ?? []}
          steps={uiReport?.steps}
          videoUrl={uiReport?.videoUrl}
        />
      </Modal>

      {/* 持久化证据（无需重跑）：最近一次 UI 执行的截图 + 视频 */}
      <Modal open={lastRunShotOpen} title={`执行截图与视频 · ${c.id}（${(c.lastRun?.stepShots ?? []).length} 张）`}
        width="max-w-5xl" onClose={() => setLastRunShotOpen(false)}
        footer={<Btn v="ghost" onClick={() => setLastRunShotOpen(false)}>关闭</Btn>}>
        <StepShotsGallery
          shots={c.lastRun?.stepShots ?? []}
          steps={c.lastRun?.steps}
          videoUrl={c.lastRun?.videoUrl}
        />
      </Modal>

      {/* Maestro 脚本草稿预览（IR + 脚本，明确标注未真机执行） */}
      <Modal open={appPreviewOpen} title={`Maestro 脚本草稿 · ${c.id}`} width="max-w-4xl"
        onClose={() => setAppPreviewOpen(false)}
        footer={<Btn v="ghost" onClick={() => setAppPreviewOpen(false)}>关闭</Btn>}>
        <div className="space-y-3">
          <div className="rounded border border-amber-200 bg-amber-50 px-2 py-1.5 text-[11px] text-amber-700">
            这是 Maestro 脚本草稿（未真机执行）。定位不确定处已标注，确认前请人工核对；环境齐备后点「真机执行」。
          </div>
          {appResult?.preview?.warnings?.length ? (
            <div className="rounded border border-line bg-ink-50 px-2 py-1.5 text-[10px] leading-4 text-ink-600">
              {appResult.preview.warnings.map((w, i) => <div key={i}>· {w}</div>)}
            </div>
          ) : null}
          <div className="overflow-hidden rounded border border-line">
            {(appResult?.preview?.irSteps ?? []).map((s) => (
              <div key={s.index} className="flex items-center gap-2 border-b border-line/60 px-2 py-1 text-[10px] last:border-0">
                <span className="w-5 shrink-0 font-mono text-ink-400">{s.index}</span>
                <Tag t={s.keyword} c="blue" dot={false} />
                <span className="min-w-0 flex-1 truncate text-ink-700">{s.raw}</span>
                {s.note && <span className="shrink-0 text-amber-600">{s.note}</span>}
              </div>
            ))}
          </div>
          <pre className="max-h-56 overflow-auto rounded bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
            {appResult?.preview?.script ?? ""}
          </pre>
        </div>
      </Modal>
    </div>
  );
}
