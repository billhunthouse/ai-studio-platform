import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { appAutoApi, testcasesApi } from "@/api";
import type { AppCase, AppEngineChoice, AppRun, AppRunningCase, Device } from "@/api/app-types";
import type { TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useAutoRefresh } from "@/hooks/useAutoRefresh";
import { useApp } from "@/store/app";
import { Btn, Card, Stat } from "@/components/ui";
import { AppRunLive } from "./app/AppRunLive";
import { AppCaseLibrary } from "./app/AppCaseLibrary";
import { AppCaseDetailDrawer } from "./app/AppCaseDetailDrawer";
import { AppRunHistory } from "./app/AppRunHistory";
import { AppRunDetailDrawer } from "./app/AppRunDetailDrawer";
import { runsOfCase } from "./app/runUtils";
import { buildDeviceOptions } from "./app/deviceOptions";

/**
 * App 自动化用例主页面：用例库与执行记录合并为单页联动。
 * 顶部统一实时进度；点用例详情联动下方执行记录；执行结果可回看证据、重跑。
 */
export function AppCases() {
  const { toast, addTask } = useApp();
  const cases = useAsync(() => appAutoApi.cases(), [], [] as AppCase[]);
  const devices = useAsync(() => appAutoApi.devices(), [], [] as Device[]);
  useAutoRefresh(() => { void appAutoApi.devices().then(devices.setData).catch(() => {}); }, 10000);
  const functional = useAsync(() => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const runs = useAsync(() => appAutoApi.runs(), [], [] as AppRun[]);
  const [device, setDevice] = useState("");
  const [engine, setEngine] = useState<AppEngineChoice>("auto");
  const [rootMode, setRootMode] = useState(false);
  const [resetData, setResetData] = useState(false);
  const [detail, setDetail] = useState<AppCase | null>(null);
  const [focusCase, setFocusCase] = useState<AppCase | null>(null);
  const [runDetail, setRunDetail] = useState<AppRun | null>(null);
  const [liveId, setLiveId] = useState("");
  const [running, setRunning] = useState<Record<string, string>>({});
  const [syncing, setSyncing] = useState(false);
  const [busy, setBusy] = useState(false);
  const synced = useRef(false);
  const panelRef = useRef<HTMLDivElement>(null);
  const historyRef = useRef<HTMLDivElement>(null);

  /** App 项目已有 caseType=app 的用例，但自动化用例库为空时，先规则编译成草稿（人工确认后才可执行）。 */
  const appSourceCases = useMemo(
    () => functional.data.filter((c) => c.caseType === "app"),
    [functional.data],
  );
  const pendingCount = useMemo(() => {
    const syncedIds = new Set(cases.data.map((c) => c.sourceCaseId));
    return appSourceCases.filter((c) => !syncedIds.has(c.id)).length;
  }, [appSourceCases, cases.data]);

  const reloadAll = useCallback(() => {
    cases.reload(); devices.reload(); runs.reload();
  }, [cases.reload, devices.reload, runs.reload]);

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

  // 轮询正在执行的用例：后端以任务状态为准，页面关闭重进也能正确拦截重复提交
  useEffect(() => {
    let alive = true;
    const load = () => {
      appAutoApi.runningCases().then((items: AppRunningCase[]) => {
        if (!alive) return;
        const next: Record<string, string> = {};
        for (const item of items) if (item.runId) next[item.caseId] = item.runId;
        setRunning(next);
      }).catch(() => { /* 轮询失败不打断页面，下次重试 */ });
    };
    load();
    const timer = window.setInterval(load, 2000);
    return () => { alive = false; window.clearInterval(timer); };
  }, []);

  const online = useMemo(
    () => devices.data.filter((d) => d.status === "在线" && d.occupancy !== "执行中" && !d.isDemo),
    [devices.data],
  );
  const deviceOptions = useMemo(() => buildDeviceOptions(devices.data), [devices.data]);

  const selectedDevice = devices.data.find((d) => d.id === device);
  // 换到没有 root 的设备时自动关掉 Root 模式，避免带着无效开关去执行
  useEffect(() => {
    if (rootMode && selectedDevice && selectedDevice.rootAvailable === false) setRootMode(false);
  }, [rootMode, selectedDevice]);

  const focusProgress = useCallback((id: string) => {
    setLiveId(id);
    window.setTimeout(() => panelRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  }, []);
  const focusHistory = useCallback(() => {
    window.setTimeout(() => historyRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 0);
  }, []);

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
  const sync = () => void appAutoApi.syncCases().then((r) => {
    toast(r.count ? `已同步 ${r.count} 条草稿` : "没有待同步的 App 用例");
    cases.reload();
  }).catch((e) => toast(e instanceof Error ? e.message : "同步失败"));

  const showRunning = (item: AppCase, id: string) => {
    focusProgress(id);
    toast(`「${item.title}」正在执行中，已为你打开进度面板；请勿重复提交`);
  };
  const start = async (item: AppCase) => {
    const active = running[item.id];
    if (active) { showRunning(item, active); return; }
    if (item.status !== "已确认") { toast("请先人工确认后再执行"); return; }
    if (!device) { toast("请选择在线空闲设备"); return; }
    if (!online.some((d) => d.id === device)) { toast("所选设备当前不可用，请重新选择"); return; }
    try {
      const result = await appAutoApi.startRun({ caseId: item.id, deviceId: device, mode: engine, root: rootMode, resetAppData: resetData });
      setRunning((prev) => ({ ...prev, [item.id]: result.run.id }));
      setFocusCase(item);
      focusProgress(result.run.id);
      toast(`任务已提交（${result.adapter}适配器），执行进度已展开在页面上方`);
      devices.reload();
      cases.reload();
    } catch (e) {
      const message = e instanceof Error ? e.message : "执行提交失败";
      toast(message.includes("正在执行中") ? message : `执行提交失败：${message}`);
    }
  };

  /** 重跑：只重跑失败步骤，不做全量重跑；有 caseId 时保留用例上下文。 */
  const rerun = async (run: AppRun) => {
    const failed = (run.steps ?? []).filter((s) => s.status === "失败").map((s) => s.index);
    const subset = failed.length ? (run.irSteps ?? []).filter((s) => failed.includes(s.index)) : run.irSteps ?? [];
    if (!run.deviceId || !subset.length) {
      await addTask(`App 重跑 · ${run.flow}`, "App", () => appAutoApi.execute(run.flow, run.device));
      toast("已提交兼容重跑（历史记录缺少步骤参数，走旧执行入口）");
      return;
    }
    setBusy(true);
    try {
      const result = await appAutoApi.startRun({
        // 同上：caseId 缺失时归一成空串，避免 pydantic 422
        caseId: run.caseId ?? "", flow: run.flow, deviceId: run.deviceId, irSteps: subset, mode: engine, root: rootMode, resetAppData: resetData,
      });
      setDetail(null);
      setRunDetail(null);
      focusProgress(result.run.id);
      toast(`已提交失败步骤重跑（${failed.length} 步），可在实时视图查看`);
    } catch (e) { toast(e instanceof Error ? e.message : "重跑失败"); }
    finally { setBusy(false); }
  };

  /**
   * 全量回归：把当前列表里带 irSteps 的执行记录逐条重新提交真机执行。
   *
   * 约束（都是真实限制，不静默吞掉）：
   * - 必须选中在线空闲设备，否则后端 /runs/start 直接 409
   * - 一条记录都没法重跑时如实提示，不假装已提交
   * - 设备同一时刻只能跑一条：提交成功后要等这条跑完（设备回到空闲）再提交下一条，
   *   否则后端按「设备正在执行其他任务」返回 409，后面的记录全被拒。
   */
  const regression = async () => {
    if (!device) { toast("请先在上方选择在线空闲设备"); return; }
    if (!online.some((d) => d.id === device)) { toast("所选设备当前不可用，请重新选择"); return; }
    const targets = (focusCase ? runsOfCase(runs.data, focusCase) : runs.data)
      .filter((r) => (r.irSteps ?? []).length > 0);
    if (!targets.length) {
      toast("没有可回归的执行记录（历史记录缺少步骤参数，请在用例库直接执行）");
      return;
    }
    setBusy(true);
    let submitted = 0;
    const errors: string[] = [];
    const waitDeviceIdle = async (timeoutMs: number) => {
      const deadline = Date.now() + timeoutMs;
      while (Date.now() < deadline) {
        await new Promise((r) => window.setTimeout(r, 3000));
        try {
          const list = await appAutoApi.devices();
          const cur = list.find((d) => d.id === device);
          if (cur && cur.status === "在线" && cur.occupancy !== "执行中") return true;
        } catch { /* 轮询失败继续等，下一次再试 */ }
      }
      return false;
    };
    try {
      for (let i = 0; i < targets.length; i += 1) {
        const run = targets[i];
        try {
          const result = await appAutoApi.startRun({
            // 后端 StartBody.caseId 是 str 而非 Optional[str]，传 null 会被 pydantic 判 422。
            // 历史记录没有 caseId 时必须归一成空串。
            caseId: run.caseId ?? "",
            flow: run.flow, deviceId: device, irSteps: run.irSteps, mode: engine, root: rootMode, resetAppData: resetData,
          });
          submitted += 1;
          if (submitted === 1) focusProgress(result.run.id);
        } catch (e) {
          errors.push(`${run.id}：${e instanceof Error ? e.message : "提交失败"}`);
          continue;
        }
        // 还有下一条要跑：等这条把设备让出来（单条真机执行约 40~60s）
        if (i < targets.length - 1) {
          const idle = await waitDeviceIdle(180000);
          if (!idle) {
            errors.push(`设备 ${device} 180s 内未释放，剩余 ${targets.length - i - 1} 条未提交`);
            break;
          }
        }
      }
      if (submitted) {
        toast(`已提交 ${submitted} 条回归任务${errors.length ? `，${errors.length} 条未提交` : ""}`);
        runs.reload();
        devices.reload();
      } else {
        toast(`回归未提交：${errors[0] ?? "无可执行记录"}`);
      }
    } finally { setBusy(false); }
  };

  const openCase = (item: AppCase) => {
    setRunDetail(null);
    setDetail(item);
    setFocusCase(item);
  };
  const openRun = (run: AppRun) => {
    setDetail(null);
    setRunDetail(run);
  };
  const viewAllRuns = () => {
    setDetail(null);
    focusHistory();
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-3">
        <Stat label="用例总数" value={cases.data.length} hint="含草稿与已确认" />
        <Stat label="已确认" value={cases.data.filter((c) => c.status === "已确认").length} hint="可执行资产" />
        <Stat label="草稿" value={cases.data.filter((c) => c.status === "草稿").length} hint="需人工复核" />
        <Stat label="待生成" value={pendingCount} hint="来自项目 App 测试用例" />
      </div>

      {liveId && <div ref={panelRef}>
        <Card title="实时执行进度" extra={<Btn v="ghost" size="sm" onClick={() => setLiveId("")}>收起</Btn>}>
          <AppRunLive runId={liveId} onDone={reloadAll} />
        </Card>
      </div>}

      <AppCaseLibrary
        cases={cases.data} loading={cases.loading}
        device={device} onDevice={setDevice} deviceOptions={deviceOptions}
        engine={engine} onEngine={setEngine} engineDevice={devices.data.find((d) => d.id === device)}
        rootMode={rootMode} onRootMode={setRootMode} resetData={resetData} onResetData={setResetData}
        running={running} syncing={syncing} pendingCount={pendingCount} onSync={sync}
        functional={functional.data}
        onOpenDetail={openCase} onConfirm={confirm} onRemove={remove} onRun={start}
        onChanged={() => cases.reload()}
      />

      <div ref={historyRef}>
        <AppRunHistory
          runs={runs.data} loading={runs.loading} error={runs.error} reload={() => runs.reload()}
          focusCase={focusCase} onClearFocus={() => setFocusCase(null)}
          onOpenRun={openRun} onRerun={rerun} onLive={focusProgress} busy={busy}
          onRegression={device && online.some((d) => d.id === device) ? regression : undefined}
          regressionHint={device ? `把记录重新提交到 ${device} 执行` : "请先在上方选择在线空闲设备"}
        />
      </div>

      <AppCaseDetailDrawer
        detail={detail} runs={runs.data} onClose={() => setDetail(null)}
        onOpenRun={openRun} onRerun={rerun} onViewAll={viewAllRuns} onSaved={() => cases.reload()} busy={busy}
      />
      <AppRunDetailDrawer
        run={runDetail} onClose={() => setRunDetail(null)}
        onRerun={rerun} onLive={focusProgress} busy={busy}
      />
    </div>
  );
}
