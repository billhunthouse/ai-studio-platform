import { useEffect, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppEngineChoice, AppIrStep, Device, FlowAssertLayer, FlowLocatorStrategy, FlowNode } from "@/api/app-types";
import { useAsync } from "@/hooks/useAsync";
import { useAutoRefresh } from "@/hooks/useAutoRefresh";
import { useApp } from "@/store/app";
import { VariableHint } from "@/components/business";
import { Btn, Card, Empty, Field, Input, Select, Skeleton, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { AppCaseGenerateModal } from "./app/AppCaseGenerateModal";
import { FlowToolbar } from "./app/FlowToolbar";
import {
  ASSERT_OPTIONS, FIELDS, LOCATOR_OPTIONS, LOCATOR_TYPES, NODE_TYPES, NODE_TO_IR_KEYWORD,
  makeNode, stringifyConfig,
} from "./app/flowMeta";

export function UiFlow() {
  const { data, setData, loading, error, reload } = useAsync(() => appAutoApi.flows(), [], [] as FlowNode[]);
  const { data: devices, setData: setDevices } = useAsync(() => appAutoApi.devices(), [], [] as Device[]);
  useAutoRefresh(() => { void appAutoApi.devices().then(setDevices).catch(() => {}); }, 10000);
  const [nodes, setNodes] = useState<FlowNode[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [flowName, setFlowName] = useState("UI Flow 试运行");
  const [device, setDevice] = useState("");
  const [engine, setEngine] = useState<AppEngineChoice>("auto");
  const [rootMode, setRootMode] = useState(false);
  const [resetData, setResetData] = useState(false);
  const [genOpen, setGenOpen] = useState(false);
  const { addTask, toast } = useApp();

  useEffect(() => { setNodes(data); }, [data]);
  // 在线且空闲的候选设备：真实接入的排前面（演示设备/离线设备只作备选，默认不选）
  const candidates = devices
    .filter((d) => d.status === "在线" && d.occupancy !== "执行中")
    .sort((a, b) => Number(Boolean(a.isDemo)) - Number(Boolean(b.isDemo)));
  useEffect(() => {
    const available = candidates.map((d) => d.name);
    if (available.length && !available.includes(device)) setDevice(available[0]);
  }, [devices, device]);

  const availableDevices = candidates.map((d) => d.name);
  const currentDevice = devices.find((d) => d.name === device);
  // 换到没有 root 的设备时自动关掉 Root 模式
  useEffect(() => {
    if (rootMode && currentDevice && currentDevice.rootAvailable === false) setRootMode(false);
  }, [rootMode, currentDevice]);
  const current = nodes.find((n) => n.id === selected);
  const color = (type: string) => NODE_TYPES.find((n) => n[0] === type)?.[1] ?? "bg-slate-900";

  const update = (id: string, patch: Partial<FlowNode>) => {
    setNodes((prev) => prev.map((n) => (n.id === id ? { ...n, ...patch } : n)));
  };

  const updateParam = (key: string, value: string) => {
    if (!current) return;
    const params = { ...(current.params ?? {}), [key]: value };
    update(current.id, { params, config: stringifyConfig({ ...current, params }) });
  };

  const move = (id: string, delta: number) => {
    setNodes((prev) => {
      const i = prev.findIndex((n) => n.id === id);
      const j = i + delta;
      if (i < 0 || j < 0 || j >= prev.length) return prev;
      const next = [...prev];
      [next[i], next[j]] = [next[j], next[i]];
      return next;
    });
  };

  const add = (type: string) => {
    const node = makeNode(type);
    setNodes([...nodes, node]);
    setSelected(node.id);
  };

  const reset = () => {
    if (!current) return;
    const fresh = makeNode(current.type);
    update(current.id, { ...fresh, id: current.id, label: current.label });
  };

  const save = async () => {
    const normalized = nodes.map((n) => ({ ...n, config: stringifyConfig(n) }));
    setData(await appAutoApi.saveFlow(normalized));
    toast("UI Flow 已保存");
  };

  const run = async () => {
    if (nodes.length === 0) { toast("请先添加流程节点"); return; }
    // 设备下拉存的是名称，正式执行接口要 deviceId
    const dev = devices.find((d) => d.name === device && d.status === "在线" && d.occupancy !== "执行中" && !d.isDemo);
    if (!dev) { toast("当前没有在线且空闲的设备，无法试运行"); return; }
    const hasCoordinate = nodes.some((n) => n.locatorStrategy === "坐标");
    const irSteps: AppIrStep[] = nodes.map((n, i) => ({
      index: i + 1,
      keyword: NODE_TO_IR_KEYWORD[n.type] ?? "design_check",
      args: n.params ?? {},
      raw: n.label || n.type,
      confidence: "medium",
    }));
    // 走正式执行入口（真实下发到真机、逐步留证据），旧的 /app/runs 只是占位假成功
    const result = await addTask(`App Flow 试运行 · ${flowName}`, "App", () =>
      appAutoApi.startRun({ flow: flowName, deviceId: dev.id, irSteps, mode: engine, root: rootMode, resetAppData: resetData }),
    );
    if (!result) return;
    toast(hasCoordinate
      ? `已在 ${dev.name} 提交试运行；流程含临时坐标定位，建议尽快改为语义定位`
      : `已在 ${dev.name} 提交试运行，执行记录 ${result.run.id}`);
  };

  if (error) {
    return (
      <Card title="UI Flow 编排">
        <Empty text={`流程加载失败：${error}`} action={<Btn onClick={reload}>重试</Btn>} />
      </Card>
    );
  }

  return (
    <div className="grid grid-cols-[240px_minmax(0,1fr)_320px] gap-4">
      <Card title="步骤库" className="[&>div]:p-3">
        <div className="mb-3 border-b border-ink-100 pb-3">
          <Btn className="w-full" onClick={() => setGenOpen(true)}>从功能用例生成步骤与脚本</Btn>
          <div className="mt-1.5 text-[10px] leading-4 text-ink-500">
            IR 步骤 + Maestro 脚本草稿，可存为「自动化用例」；确认后执行，截图与适配留在同页下方的执行记录。
          </div>
        </div>
        {NODE_TYPES.map(([t, c]) => (
          <button key={t} onClick={() => add(t)} className="flex w-full items-center gap-2 rounded px-2 py-2 text-xs hover:bg-ink-50">
            <span className={cx("h-2.5 w-2.5 rounded-sm", c)} />{t}
          </button>
        ))}
        <div className="mt-4 space-y-1.5 text-[11px] leading-5 text-ink-500">
          <div>· 语义定位优先，图像/OCR 兜底。</div>
          <div>· 坐标仅作临时手段，需标记并尽快替换。</div>
          <div>· 录制结果仅作草稿，人工复核后入库。</div>
        </div>
      </Card>

      <section className="flex h-[600px] flex-col overflow-hidden rounded-card border border-line bg-white">
        <FlowToolbar
          flowName={flowName} onFlowName={setFlowName}
          engine={engine} onEngine={setEngine}
          rootMode={rootMode} onRootMode={setRootMode}
          resetData={resetData} onResetData={setResetData}
          device={device} onDevice={setDevice}
          devices={devices} deviceNames={availableDevices}
          onGenerate={() => setGenOpen(true)}
          onRecord={() => toast("录制草稿需人工复核、转为语义步骤后方可入库")}
          onSave={() => void save()}
          onRun={() => void run()}
        />
        <div className="relative flex-1 overflow-auto" style={{ backgroundImage: "radial-gradient(#cbd5e1 1px, transparent 1px)", backgroundSize: "16px 16px" }}>
          {loading ? (
            <div className="space-y-3 p-6"><Skeleton className="h-20 w-80" /><Skeleton className="h-20 w-80" /><Skeleton className="h-20 w-80" /></div>
          ) : nodes.length === 0 ? (
            <Empty className="h-full" text="从左侧添加步骤，构建 App 自动化流程" />
          ) : (
            <div className="space-y-3 p-6 pl-8">
              {nodes.map((n, i) => (
                <div key={n.id} className="relative">
                  <button onClick={() => setSelected(n.id)} className={cx("w-[320px] overflow-hidden rounded-md border bg-white text-left shadow-sm", selected === n.id ? "ring-2 ring-brand-500" : "border-ink-300")}>
                    <div className={cx("flex justify-between px-2 py-0.5 text-[10px] text-white", color(n.type))}>
                      <span>{i + 1} · {n.type}</span>
                      <span>{n.locatorStrategy === "坐标" ? "临时" : n.locatorStrategy === "图像识别" ? "AI" : n.assertionLayer ?? ""}</span>
                    </div>
                    <div className="truncate px-2 py-1.5 text-xs text-ink-800">{n.label}</div>
                    <div className="truncate px-2 pb-1.5 font-mono text-[10px] text-ink-500">{stringifyConfig(n)}</div>
                  </button>
                  {i < nodes.length - 1 && <div className="ml-6 h-3 border-l-2 border-dashed border-ink-300" />}
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <Card title="节点配置" className="[&>div]:p-4">
        {current ? (
          <div className="space-y-3 text-xs">
            <VariableHint className="mb-3" examples={["${td_phone()}", "${td_name()}", "${timestamp()}"]} />
            <Field label="步骤名称"><Input className="w-full" value={current.label} onChange={(e) => update(current.id, { label: e.target.value })} /></Field>
            <Field label="节点类型"><Input className="w-full" value={current.type} readOnly /></Field>
            {FIELDS[current.type]?.map((f) => (
              <Field key={f.key} label={f.label} hint={f.hint}>
                <Input className="w-full" value={current.params?.[f.key] ?? ""} onChange={(e) => updateParam(f.key, e.target.value)} />
              </Field>
            ))}
            {LOCATOR_TYPES.includes(current.type) && (
              <Field label="定位策略" hint="语义定位优先，坐标仅作临时手段">
                <Select
                  opts={LOCATOR_OPTIONS}
                  value={current.locatorStrategy ?? "语义定位"}
                  onChange={(e) => update(current.id, { locatorStrategy: e.target.value as FlowLocatorStrategy })}
                />
              </Field>
            )}
            {current.type === "断言" && (
              <Field label="断言层级" hint="UI → 接口/DB → 埋点/日志，至少覆盖一层">
                <Select
                  opts={ASSERT_OPTIONS}
                  value={current.assertionLayer ?? "UI"}
                  onChange={(e) => update(current.id, { assertionLayer: e.target.value as FlowAssertLayer })}
                />
              </Field>
            )}
            <div className="grid grid-cols-2 gap-2">
              <Field label="超时(ms)"><Input type="number" className="w-full" value={current.timeoutMs ?? 3000} onChange={(e) => update(current.id, { timeoutMs: Number(e.target.value) })} /></Field>
              <Field label="重试次数"><Input type="number" className="w-full" value={current.retry ?? 1} onChange={(e) => update(current.id, { retry: Number(e.target.value) })} /></Field>
            </div>
            {current.locatorStrategy === "坐标" && <Tag t="临时坐标定位，建议替换" c="amber" />}
            <div className="flex flex-wrap gap-1 pt-2">
              <Btn v="ghost" size="sm" onClick={() => move(current.id, -1)}>上移</Btn>
              <Btn v="ghost" size="sm" onClick={() => move(current.id, 1)}>下移</Btn>
              <Btn v="ghost" size="sm" onClick={reset}>重置</Btn>
              <Btn v="danger" size="sm" onClick={() => { setNodes(nodes.filter((n) => n.id !== current.id)); setSelected(null); }}>删除节点</Btn>
            </div>
          </div>
        ) : (
          <Empty text="选择画布中的步骤进行配置" />
        )}
      </Card>
      {genOpen && (
        <AppCaseGenerateModal
          onClose={() => setGenOpen(false)}
          onConfirm={(generated, title) => {
            setNodes((prev) => [...prev, ...generated]);
            if (!nodes.length) setFlowName(title);
            setSelected(generated[0]?.id ?? null);
            toast(`已追加 ${generated.length} 步草稿，请复核后保存`);
          }}
        />
      )}
    </div>
  );
}
