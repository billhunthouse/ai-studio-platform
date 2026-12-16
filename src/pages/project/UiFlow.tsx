import { useEffect, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppEngineChoice, AppIrKeyword, AppIrStep, Device, FlowAssertLayer, FlowLocatorStrategy, FlowNode } from "@/api/app-types";
import { useAsync } from "@/hooks/useAsync";
import { useAutoRefresh } from "@/hooks/useAutoRefresh";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Select, Skeleton, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { AppCaseGenerateModal } from "./app/AppCaseGenerateModal";
import { EngineSelect } from "./app/EngineSelect";
import { RootToggle } from "./app/RootToggle";

const NODE_TYPES: [string, string][] = [
  ["启动 App", "bg-ink-600"],
  ["点击", "bg-brand-500"],
  ["输入", "bg-indigo-500"],
  ["滑动", "bg-cyan-600"],
  ["等待", "bg-ink-500"],
  ["图像识别", "bg-emerald-500"],
  ["断言", "bg-violet-500"],
  ["截图", "bg-amber-600"],
  ["人工核对", "bg-slate-500"],
];

const DEFAULT_PARAMS: Record<string, Record<string, string>> = {
  "启动 App": { package: "com.demo.member", wait: "1500" },
  点击: { value: "id=mine_tab" },
  输入: { value: "id=phone_input", text: "13800000000" },
  滑动: { from: "540,1900", to: "540,600" },
  等待: { ms: "1000" },
  图像识别: { template: "icon.png", threshold: "0.9" },
  断言: { expected: "会员昵称", actual: "" },
  截图: { filename: "step.png" },
  "人工核对": { note: "请人工补全步骤" },
};

const FIELDS: Record<string, { key: string; label: string; hint?: string }[]> = {
  "启动 App": [{ key: "package", label: "包名" }, { key: "wait", label: "等待启动(ms)" }],
  点击: [{ key: "value", label: "定位表达式", hint: "语义 id=...；图像 template=...；坐标 x=..., y=..." }],
  输入: [{ key: "value", label: "定位表达式" }, { key: "text", label: "输入文本" }],
  滑动: [{ key: "from", label: "起点 x,y" }, { key: "to", label: "终点 x,y" }],
  等待: [{ key: "ms", label: "等待时长(ms)" }],
  图像识别: [{ key: "template", label: "模板文件" }, { key: "threshold", label: "匹配阈值" }],
  断言: [{ key: "expected", label: "期望值" }, { key: "actual", label: "实际值（可后补）" }],
  截图: [{ key: "filename", label: "文件名" }],
  "人工核对": [{ key: "note", label: "核对说明", hint: "抽象步骤需人工明确页面元素与操作" }],
};

const LOCATOR_OPTIONS: FlowLocatorStrategy[] = ["语义定位", "图像识别", "坐标"];
const ASSERT_OPTIONS: FlowAssertLayer[] = ["UI", "接口/DB", "埋点/日志"];
const LOCATOR_TYPES = ["点击", "输入", "滑动"];

/** 画布节点类型 → App IR 关键字。试运行要走正式执行入口，不能把中文类型直接当 keyword。 */
const NODE_TO_IR_KEYWORD: Record<string, AppIrKeyword> = {
  "启动 App": "launch",
  点击: "click",
  输入: "input",
  滑动: "swipe",
  等待: "wait",
  图像识别: "image",
  断言: "assert",
  截图: "screenshot",
  人工核对: "design_check",
};

const stringifyConfig = (n: FlowNode) => {
  const params = n.params;
  if (!params || Object.keys(params).length === 0) return n.config;
  return Object.entries(params).map(([k, v]) => `${k}=${v}`).join(", ");
};

const makeNode = (type: string): FlowNode => {
  const params = { ...(DEFAULT_PARAMS[type] ?? {}) };
  return {
    id: `F-${Date.now()}`,
    type,
    label: type,
    config: Object.entries(params).map(([k, v]) => `${k}=${v}`).join(", "),
    params,
    timeoutMs: type === "等待" ? Number(params.ms ?? 1000) + 2000 : 3000,
    retry: type === "等待" ? 0 : 1,
    locatorStrategy: LOCATOR_TYPES.includes(type) ? "语义定位" : type === "图像识别" ? "图像识别" : undefined,
    assertionLayer: type === "断言" ? "UI" : undefined,
  };
};

export function UiFlow() {
  const { data, setData, loading, error, reload } = useAsync(() => appAutoApi.flows(), [], [] as FlowNode[]);
  const { data: devices, setData: setDevices } = useAsync(() => appAutoApi.devices(), [], [] as Device[]);
  useAutoRefresh(() => { void appAutoApi.devices().then(setDevices).catch(() => {}); }, 10000);
  const [nodes, setNodes] = useState<FlowNode[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [flowName, setFlowName] = useState("会员中心巡检");
  const [device, setDevice] = useState("");
  const [engine, setEngine] = useState<AppEngineChoice>("auto");
  const [rootMode, setRootMode] = useState(false);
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
    const dev = devices.find((d) => d.name === device && d.status === "在线" && d.occupancy !== "执行中");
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
      appAutoApi.startRun({ flow: flowName, deviceId: dev.id, irSteps, mode: engine, root: rootMode }),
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
        {/* 工具栏拆两行：上行是流程/引擎/设备，下行是操作按钮。单行放不下时「试运行」会被裁掉 */}
        <div className="flex shrink-0 flex-col gap-2 border-b border-ink-100 px-4 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <Input className="w-44" value={flowName} onChange={(e) => setFlowName(e.target.value)} aria-label="流程名称" />
            <div className="min-w-2 flex-1" />
            <EngineSelect value={engine} onChange={setEngine} device={devices.find((d) => d.name === device)} />
            <RootToggle checked={rootMode} onChange={setRootMode} available={devices.find((d) => d.name === device)?.rootAvailable} reason={devices.find((d) => d.name === device)?.rootReason} />
            <Select
              opts={availableDevices.length ? availableDevices : ["暂无空闲设备"]}
              value={device}
              onChange={(e) => setDevice(e.target.value)}
              aria-label="试运行设备"
              className="max-w-[220px]"
            />
          </div>
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Btn v="secondary" size="sm" onClick={() => setGenOpen(true)}>从功能用例生成</Btn>
            <Btn v="ghost" size="sm" onClick={() => toast("录制草稿需人工复核、转为语义步骤后方可入库")}>录制</Btn>
            <Btn v="ghost" size="sm" onClick={save}>保存</Btn>
            <Btn size="sm" onClick={run}>试运行</Btn>
          </div>
        </div>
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
