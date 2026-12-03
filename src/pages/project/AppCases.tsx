import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { appAutoApi, testcasesApi } from "@/api";
import type { AppCase, Device } from "@/api/app-types";
import type { TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Modal, Select, Stat, Table, Tag, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { AppRunLive } from "./app/AppRunLive";

const scanTone = (v: string): "green" | "amber" | "red" => (v === "passed" ? "green" : v === "warned" ? "amber" : "red");

export function AppCases() {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const cases = useAsync(() => appAutoApi.cases(), [], [] as AppCase[]);
  const devices = useAsync(() => appAutoApi.devices(), [], [] as Device[]);
  const functional = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const [keyword, setKeyword] = useState("");
  const [detail, setDetail] = useState<AppCase | null>(null);
  const [batchOpen, setBatchOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [device, setDevice] = useState("");
  const [runId, setRunId] = useState("");
  const [syncing, setSyncing] = useState(false);
  const synced = useRef(false);

  /** App 项目已有 caseType=app 的用例，但自动化用例库为空时，先规则编译成草稿（人工确认后才可执行）。 */
  const appSourceCases = useMemo(
    () => functional.data.filter((c) => c.caseType === "app"),
    [functional.data],
  );
  const pendingCount = useMemo(() => {
    const syncedIds = new Set(cases.data.map((c) => c.sourceCaseId));
    return appSourceCases.filter((c) => !syncedIds.has(c.id)).length;
  }, [appSourceCases, cases.data]);

  useEffect(() => {
    if (synced.current || cases.loading || functional.loading || cases.data.length > 0) return;
    if (!appSourceCases.length) return;
    synced.current = true;
    setSyncing(true);
    appAutoApi.syncCases().then((r) => {
      if (r.count) toast(`已从 ${r.count} 条 App 用例生成自动化草稿，需人工确认后执行`);
      cases.reload();
    }).catch((e) => toast(e instanceof Error ? e.message : "同步 App 用例失败"))
      .finally(() => setSyncing(false));
  }, [appSourceCases.length, cases.data.length, cases.loading, functional.loading, cases.reload, toast]);

  const online = useMemo(() => devices.data.filter((d) => d.status === "在线" && d.occupancy !== "执行中"), [devices.data]);
  const reload = useCallback(() => { cases.reload(); devices.reload(); }, [cases.reload, devices.reload]);
  const list = useMemo(() => cases.data.filter((c) => c.title.toLowerCase().includes(keyword.toLowerCase())), [cases.data, keyword]);

  const confirm = async (item: AppCase) => {
    try {
      await appAutoApi.confirmCase(item.id);
      toast("已确认入库，可作为正式资产执行");
      cases.reload();
    } catch (e) { toast(e instanceof Error ? e.message : "确认失败"); }
  };

  const remove = async (item: AppCase) => {
    try {
      await appAutoApi.deleteCase(item.id);
      toast("草稿已删除");
      cases.reload();
    } catch (e) { toast(e instanceof Error ? e.message : "删除失败"); }
  };

  const batch = async () => {
    if (!picked.length) { toast("请先勾选功能用例"); return; }
    setBusy(true);
    try {
      const result = await appAutoApi.batchGenerate(picked);
      toast(`批量生成 ${result.count} 条草稿${result.skipped.length ? `，跳过 ${result.skipped.length} 条` : ""}`);
      setBatchOpen(false);
      setPicked([]);
      cases.reload();
    } catch (e) { toast(e instanceof Error ? e.message : "批量生成失败"); }
    finally { setBusy(false); }
  };

  const start = async (item: AppCase) => {
    if (item.status !== "已确认") { toast("请先人工确认后再执行"); return; }
    if (!device) { toast("请选择在线空闲设备"); return; }
    try {
      const result = await appAutoApi.startRun({ caseId: item.id, deviceId: device });
      setRunId(result.run.id);
      toast(`任务已提交（${result.adapter}适配器），可在下方查看实时进度`);
      devices.reload();
      cases.reload();
    } catch (e) { toast(e instanceof Error ? e.message : "执行提交失败"); }
  };

  // App 项目的用例既可能是 caseType=app，也可能是 functional（从功能点挖掘），两者都可作为自动化草稿来源
  const options = functional.data
    .filter((c) => c.caseType === "app" || c.caseType === "functional" || (!c.caseType && !c.relatedApi))
    .map((c) => `${c.id} · ${c.title}`);
  const chosenIds = picked.map((id) => options.find((o) => o.startsWith(`${id} ·`))).filter(Boolean) as string[];

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-3">
        <Stat label="用例总数" value={cases.data.length} hint="含草稿与已确认" />
        <Stat label="已确认" value={cases.data.filter((c) => c.status === "已确认").length} hint="可执行资产" />
        <Stat label="草稿" value={cases.data.filter((c) => c.status === "草稿").length} hint="需人工复核" />
        <Stat label="待生成" value={pendingCount} hint="来自项目 App 测试用例" />
      </div>

      <Card title="App 自动化用例库" extra={
        <div className="flex items-center gap-2">
          <Select opts={["选择执行设备", ...online.map((d) => `${d.id} · ${d.name}`)]} value={device}
            onChange={(e) => setDevice(e.target.value.split(" ·")[0])} />
          <Btn v="ghost" onClick={() => navigate(`/project/${projectId}/app/flow`)}>去 UI Flow 编排</Btn>
          <Btn v="secondary" loading={syncing} disabled={!pendingCount}
            onClick={() => void appAutoApi.syncCases().then((r) => {
              toast(r.count ? `已同步 ${r.count} 条草稿` : "没有待同步的 App 用例");
              cases.reload();
            }).catch((e) => toast(e instanceof Error ? e.message : "同步失败"))}>
            同步 App 用例
          </Btn>
          <Btn v="secondary" onClick={() => setBatchOpen(true)}>批量生成</Btn>
        </div>
      }>
        <Toolbar placeholder="搜索用例标题" onSearch={setKeyword} />
        <Table
          cols={["用例", "来源功能用例", "步骤", "脚本", "安全扫描", "状态", "更新时间"]}
          rows={list.map((item) => [
            item.title, item.sourceCaseId || "-", `${item.irSteps?.length ?? 0} 步`,
            item.framework || "-",
            <Tag key="scan" t={item.scan?.verdict || "passed"} c={scanTone(item.scan?.verdict || "passed")} dot={false} />,
            <Tag key="status" t={item.status} dot={false} />,
            item.updatedAt || "-",
          ])}
          actions={(i) => <>
            <Btn v="text" size="sm" onClick={() => setDetail(list[i])}>详情</Btn>
            {list[i].status === "草稿" && <Btn v="text" size="sm" onClick={() => void confirm(list[i])}>确认</Btn>}
            {list[i].status === "已确认" && <Btn v="text" size="sm" onClick={() => void start(list[i])}>执行</Btn>}
            {list[i].status === "草稿" && <Btn v="danger" size="sm" onClick={() => void remove(list[i])}>删除</Btn>}
          </>}
          loading={cases.loading}
          empty="暂无自动化用例，可在 UI Flow 生成草稿或使用批量生成"
        />
      </Card>

      {runId && <Card title="执行进度"><AppRunLive runId={runId} onDone={reload} /></Card>}

      <DetailDrawer open={!!detail} title={detail?.title || ""} onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "用例 ID", value: detail.id },
          { label: "状态", value: detail.status },
          { label: "框架", value: detail.framework },
          { label: "安全扫描", value: detail.scan?.verdict || "-" },
          { label: "步骤数", value: detail.irSteps?.length ?? 0 },
        ] : []}>
        {detail && <div className="space-y-2">
          <div className="text-[11px] font-medium text-ink-600">App IR 步骤</div>
          {detail.irSteps?.map((s) => (
            <div key={s.index} className="flex gap-2 text-[11px] text-ink-600">
              <span className="font-mono text-ink-400">{s.index}</span>
              <Tag t={s.keyword} c="blue" dot={false} />
              <span className="min-w-0 flex-1 truncate">{s.raw}</span>
              {s.confidence === "low" && <span className="text-rose-600">需核对</span>}
            </div>
          ))}
          <div className="pt-2 text-[11px] font-medium text-ink-600">Maestro Flow 草稿（图像步骤需人工替换）</div>
          <pre className="max-h-80 overflow-auto rounded-lg bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
            {detail.script}
          </pre>
        </div>}
      </DetailDrawer>

      <Modal open={batchOpen} title="批量生成 App 自动化用例" width="max-w-xl" onClose={() => setBatchOpen(false)}
        footer={<>
          <Btn v="ghost" onClick={() => setBatchOpen(false)}>取消</Btn>
          <Btn loading={busy} disabled={!picked.length} onClick={() => void batch()}>生成草稿</Btn>
        </>}>
        <Field label="功能用例" hint="生成结果全部为草稿，需逐条人工确认后才能执行">
          <div className="max-h-72 space-y-1 overflow-auto rounded-lg border border-line p-2">
            {options.length ? options.map((opt) => {
              const id = opt.split(" ·")[0];
              return <label key={opt} className="flex cursor-pointer items-center gap-2 rounded px-2 py-1.5 text-[12px] hover:bg-ink-50">
                <input type="checkbox" checked={picked.includes(id)} onChange={(e) => setPicked((prev) =>
                  e.target.checked ? [...prev, id] : prev.filter((x) => x !== id))} />
                <span className="truncate">{opt}</span>
              </label>;
            }) : <Empty text="暂无功能用例" />}
          </div>
        </Field>
        <div className="mt-2 text-[11px] text-ink-500">已选 {chosenIds.length} 条；每条生成 App IR、Maestro 脚本草稿与安全扫描结果。</div>
      </Modal>
    </div>
  );
}
