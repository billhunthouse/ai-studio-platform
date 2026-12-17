import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { appAutoApi } from "@/api";
import type { AppCase, AppEngineChoice, AppSchedule, Device } from "@/api/app-types";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Modal, Select, Table, Tag, Toolbar } from "@/components/ui";
import { OneLinerModal } from "../one-liner/OneLinerModal";
import { EngineSelect } from "./EngineSelect";
import { RootToggle } from "./RootToggle";

const scanTone = (v: string): "green" | "amber" | "red" => (v === "passed" ? "green" : v === "warned" ? "amber" : "red");

/** 自动化用例库：搜索、列表、批量生成与一句话生成入口。 */
export function AppCaseLibrary({ cases, loading, device, onDevice, deviceOptions, engine, onEngine, engineDevice, rootMode, onRootMode, resetData, onResetData, running, syncing, pendingCount, onSync, functional, onOpenDetail, onConfirm, onRemove, onRun, onChanged }: {
  cases: AppCase[];
  loading: boolean;
  device: string;
  onDevice: (v: string) => void;
  deviceOptions: { label: string; value: string; disabled?: boolean }[];
  engine: AppEngineChoice;
  onEngine: (v: AppEngineChoice) => void;
  engineDevice?: Device;
  rootMode: boolean;
  onRootMode: (v: boolean) => void;
  resetData: boolean;
  onResetData: (v: boolean) => void;
  running: Record<string, string>;
  syncing: boolean;
  pendingCount: number;
  onSync: () => void;
  functional: TestCase[];
  onOpenDetail: (c: AppCase) => void;
  onConfirm: (c: AppCase) => void;
  onRemove: (c: AppCase) => void;
  onRun: (c: AppCase) => void;
  onChanged: () => void;
}) {
  const { toast, projectId } = useApp();
  const navigate = useNavigate();
  const [keyword, setKeyword] = useState("");
  const [batchOpen, setBatchOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [oneLinerOpen, setOneLinerOpen] = useState(false);
  const [schedOpen, setSchedOpen] = useState(false);
  const [schedName, setSchedName] = useState("App 定时回归");
  const [cron, setCron] = useState("0 2 * * *");
  const [schedules, setSchedules] = useState<AppSchedule[]>([]);
  const [schedBusy, setSchedBusy] = useState(false);

  useEffect(() => {
    if (!schedOpen) return;
    appAutoApi.schedules().then(setSchedules).catch(() => {});
  }, [schedOpen]);

  const list = useMemo(() => cases.filter((c) => c.title.toLowerCase().includes(keyword.toLowerCase())), [cases, keyword]);

  // App 项目的用例既可能是 caseType=app，也可能是 functional（从功能点挖掘），两者都可作为自动化草稿来源
  const options = functional
    .filter((c) => c.caseType === "app" || c.caseType === "functional" || (!c.caseType && !c.relatedApi))
    .map((c) => `${c.id} · ${c.title}`);
  const chosenCount = picked.length;

  const batch = async () => {
    if (!picked.length) { toast("请先勾选功能用例"); return; }
    setBusy(true);
    try {
      const result = await appAutoApi.batchGenerate(picked);
      toast(`批量生成 ${result.count} 条草稿${result.skipped.length ? `，跳过 ${result.skipped.length} 条` : ""}`);
      setBatchOpen(false);
      setPicked([]);
      onChanged();
    } catch (e) { toast(e instanceof Error ? e.message : "批量生成失败"); }
    finally { setBusy(false); }
  };

  const statusCell = (item: AppCase) => (
    <span key="status" className="inline-flex items-center gap-1">
      <Tag t={item.status} dot={false} />
      {running[item.id] && <Tag t="执行中" c="blue" dot={false} />}
    </span>
  );

  /** 批量执行：把所有已确认用例提交给后端批量调度（多设备并行，每台设备按序跑） */
  const runBatch = async () => {
    const ids = cases.filter((c) => c.status === "已确认").map((c) => c.id);
    if (!ids.length) { toast("没有已确认的用例可执行"); return; }
    if (!device) { toast("请先选择执行设备"); return; }
    setBusy(true);
    try {
      const batch = await appAutoApi.startBatch({
        caseIds: ids, deviceIds: [device], mode: engine, root: rootMode, resetAppData: resetData,
      });
      toast(`已提交批量执行 ${ids.length} 条（批次 ${batch.id}），设备空闲时自动开跑`);
      onChanged();
    } catch (e) { toast(e instanceof Error ? e.message : "批量执行提交失败"); }
    finally { setBusy(false); }
  };

  const saveSchedule = async () => {
    const ids = cases.filter((c) => c.status === "已确认").map((c) => c.id);
    if (!ids.length) { toast("没有已确认的用例可定时"); return; }
    setSchedBusy(true);
    try {
      await appAutoApi.createSchedule({
        name: schedName.trim() || "App 定时回归", cron: cron.trim(), caseIds: ids,
        deviceId: device || undefined, mode: engine, root: rootMode, resetAppData: resetData,
      });
      toast(`定时任务已保存：${cron.trim()}（${ids.length} 条用例）`);
      setSchedules(await appAutoApi.schedules());
    } catch (e) { toast(e instanceof Error ? e.message : "保存定时任务失败"); }
    finally { setSchedBusy(false); }
  };

  const removeSchedule = async (id: string) => {
    try {
      await appAutoApi.deleteSchedule(id);
      setSchedules((prev) => prev.filter((s) => s.id !== id));
      toast("定时任务已删除");
    } catch (e) { toast(e instanceof Error ? e.message : "删除失败"); }
  };

  return (
    <>
      <Card title="App 自动化用例库" extra={<span className="text-[11px] text-ink-500">{list.length} / {cases.length} 条</span>}>
        {/* 执行参数单独一行放卡片体内：Card 头部固定 h-12，控件多了会被裁掉 */}
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <Select opts={deviceOptions} value={device} className="max-w-[220px]"
            onChange={(e) => onDevice(e.target.value)} aria-label="执行设备" />
          <EngineSelect value={engine} onChange={onEngine} device={engineDevice} />
          <RootToggle checked={rootMode} onChange={onRootMode} available={engineDevice?.rootAvailable} reason={engineDevice?.rootReason} />
          <label className="inline-flex h-9 cursor-pointer items-center gap-1.5 rounded-lg border border-line bg-white px-2.5 text-[12px] text-ink-700 shadow-sm"
            title="执行前先 pm clear 被测应用，清掉登录态/本地库/弹窗计数，保证用例之间状态隔离">
            <input type="checkbox" className="h-3.5 w-3.5 accent-brand-500" checked={resetData}
              onChange={(e) => onResetData(e.target.checked)} aria-label="执行前清应用数据" />
            清应用数据
          </label>
          <div className="min-w-2 flex-1" />
          <Btn v="ghost" size="sm" onClick={() => navigate(`/project/${projectId}/app/flow`)}>去 UI Flow 编排</Btn>
          <Btn v="ghost" size="sm" onClick={() => setSchedOpen(true)}>定时回归</Btn>
          <Btn v="secondary" size="sm" loading={busy} onClick={() => void runBatch()}>批量执行</Btn>
          <Btn v="secondary" size="sm" loading={syncing} disabled={!pendingCount} onClick={onSync}>同步 App 用例</Btn>
          <Btn v="secondary" size="sm" onClick={() => setBatchOpen(true)}>批量生成</Btn>
          <Btn v="primary" size="sm" onClick={() => setOneLinerOpen(true)}>一句话生成</Btn>
        </div>
        <Toolbar placeholder="搜索用例标题" onSearch={setKeyword} />
        <Table
          cols={["用例", "来源功能用例", "步骤", "数据集", "脚本", "安全扫描", "状态", "更新时间"]}
          rows={list.map((item) => [
            item.title, item.sourceCaseId || "-", `${item.irSteps?.length ?? 0} 步`,
            `${item.datasets?.length ?? 0} 组`,
            item.framework || "-",
            <Tag key="scan" t={item.scan?.verdict || "passed"} c={scanTone(item.scan?.verdict || "passed")} dot={false} />,
            statusCell(item),
            item.updatedAt || "-",
          ])}
          actions={(i) => <>
            <Btn v="text" size="sm" onClick={() => onOpenDetail(list[i])}>详情</Btn>
            {list[i].status === "草稿" && <Btn v="text" size="sm" onClick={() => void onConfirm(list[i])}>确认</Btn>}
            {list[i].status === "已确认" && (
              <Btn v="text" size="sm" onClick={() => void onRun(list[i])}>
                {running[list[i].id] ? "执行中" : "执行"}
              </Btn>
            )}
            {list[i].status === "草稿" && <Btn v="danger" size="sm" onClick={() => void onRemove(list[i])}>删除</Btn>}
          </>}
          loading={loading}
          empty="暂无自动化用例，可在 UI Flow 生成草稿或使用批量生成"
          emptyGuide={{
            title: "暂无自动化用例",
            description: "这里是 App 自动化用例库，脚本跑在真实设备上。第一步：到「设备池」接入一台手机或模拟器，再到「UI Flow」编排流程生成草稿。",
            actionText: "接入设备",
            onAction: () => navigate(`/project/${projectId}/app`),
            linkText: "去 UI Flow 编排",
            onLink: () => navigate(`/project/${projectId}/app/flow`),
          }}
        />
      </Card>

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
        <div className="mt-2 text-[11px] text-ink-500">已选 {chosenCount} 条；每条生成 App IR、Appium 脚本草稿与安全扫描结果。</div>
      </Modal>

      <Modal open={schedOpen} title="App 定时回归" width="max-w-xl" onClose={() => setSchedOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setSchedOpen(false)}>关闭</Btn>
          <Btn loading={schedBusy} onClick={() => void saveSchedule()}>保存定时任务</Btn></>}>
        <div className="space-y-3 text-xs">
          <Field label="任务名称"><Input className="w-full" value={schedName} onChange={(e) => setSchedName(e.target.value)} /></Field>
          <Field label="cron 表达式" hint="标准 5 段：分 时 日 月 周，例如 0 2 * * * 表示每天 02:00">
            <Input className="w-full font-mono" value={cron} onChange={(e) => setCron(e.target.value)} />
          </Field>
          <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-600">
            将对「{device || "未选设备"}」按序执行全部已确认用例（{cases.filter((c) => c.status === "已确认").length} 条），
            带数据集的用例按数据集逐行执行；到点后设备空闲才开跑。
          </div>
          <div className="text-[11px] font-medium text-ink-600">已有定时任务</div>
          {schedules.length ? (
            <div className="space-y-1">
              {schedules.map((s) => (
                <div key={s.id} className="flex items-center gap-2 rounded border border-line px-2 py-1.5 text-[11px]">
                  <span className="min-w-0 flex-1 truncate text-ink-700">{s.name}</span>
                  <span className="font-mono text-ink-500">{s.cron}</span>
                  <span className="text-ink-400">{s.lastTriggeredAt || "未触发"}</span>
                  <Btn v="danger" size="sm" onClick={() => void removeSchedule(s.id)}>删除</Btn>
                </div>
              ))}
            </div>
          ) : <Empty text="还没有定时任务" />}
        </div>
      </Modal>

      {oneLinerOpen && <OneLinerModal defaultTarget="app" onClose={() => setOneLinerOpen(false)}
        onPublished={(t) => { if (t === "app") onChanged(); }} />}
    </>
  );
}
