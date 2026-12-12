import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppIrStep, AppPanelCommand, Device } from "@/api/app-types";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Field, Input, Modal, Tag } from "@/components/ui";

interface ElementNode {
  key: string;
  label: string;
  value: string;
  clickable: boolean;
}

/** 设备原图分辨率（用于把页面显示坐标换算成设备像素）。 */
interface FrameSize {
  width: number;
  height: number;
}

function parseHierarchy(xml: string): ElementNode[] {
  if (!xml) return [];
  const doc = new DOMParser().parseFromString(xml, "application/xml");
  return Array.from(doc.getElementsByTagName("node")).flatMap((node, index) => {
    const text = node.getAttribute("text") || "";
    const id = node.getAttribute("resource-id") || "";
    const desc = node.getAttribute("content-desc") || "";
    const bounds = node.getAttribute("bounds") || "";
    const match = bounds.match(/\[(\d+),(\d+)\]\[(\d+),(\d+)\]/);
    if ((!text && !id && !desc) || !match) return [];
    const x = Math.round((Number(match[1]) + Number(match[3])) / 2);
    const y = Math.round((Number(match[2]) + Number(match[4])) / 2);
    return [{
      key: `${index}-${id}-${text}`,
      label: text || desc || id.split("/").pop() || "未命名控件",
      value: `${x},${y}`,
      clickable: node.getAttribute("clickable") === "true",
    }];
  });
}

/**
 * 设备面板：实时画面（MJPEG）+ 触控 + 控件树 + 生成用例。
 *
 * 实时画面实现说明：走 `subscribeScreen` 的 fetch 流（<img> 带不了鉴权头），
 * 后端逐帧 adb screencap 转 JPEG，实测 1.5~2 fps。
 * 这是「看设备在干什么 + 点按钮」的准实时，不是 scrcpy 那种 60fps 投屏。
 * 需要高帧率时用 scrcpy 直连，面板不做这件事（见后端 app_screen 模块头）。
 */
export function AppDevicePanel({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const { toast } = useApp();
  const [screenshot, setScreenshot] = useState("");
  const [live, setLive] = useState(false);
  const [liveError, setLiveError] = useState("");
  const [frames, setFrames] = useState(0);
  const [hierarchy, setHierarchy] = useState("");
  const [selected, setSelected] = useState<ElementNode | null>(null);
  const [steps, setSteps] = useState<AppIrStep[]>([]);
  const [title, setTitle] = useState("设备面板生成用例");
  const [text, setText] = useState("{{TEST_VALUE}}");
  const [expected, setExpected] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const frameSize = useRef<FrameSize>({ width: 0, height: 0 });
  const stopRef = useRef<null | (() => void)>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);

  const elements = useMemo(() => parseHierarchy(hierarchy), [hierarchy]);
  const reset = () => {
    stopRef.current?.(); stopRef.current = null;
    setLive(false); setScreenshot(""); setHierarchy(""); setSelected(null);
    setSteps([]); setError(""); setLiveError(""); setFrames(0);
  };

  // 关闭面板 / 切设备时断开流，避免后台空转
  useEffect(() => () => { stopRef.current?.(); }, []);

  const stopLive = useCallback(() => {
    stopRef.current?.(); stopRef.current = null;
    setLive(false);
  }, []);

  const startLive = useCallback(() => {
    if (!device) return;
    stopRef.current?.();
    setLiveError(""); setFrames(0); setLive(true);
    stopRef.current = appAutoApi.subscribeScreen(
      device.id,
      (blobUrl) => { setScreenshot(blobUrl); setFrames((n) => n + 1); },
      (message) => setLiveError(message),
    );
  }, [device]);

  const send = async (type: AppPanelCommand["type"], payload: Record<string, unknown> = {}) => {
    if (!device) return;
    setBusy(type); setError("");
    try {
      let command = await appAutoApi.panelCommand(device.id, type, payload);
      const deadline = Date.now() + 45_000;
      while (command.status !== "已完成" && command.status !== "超时" && Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 700));
        command = await appAutoApi.panelCommandResult(device.id, command.id);
      }
      if (command.status !== "已完成") throw new Error(command.error || "本地助手响应超时");
      const result = command.result;
      const shot = result?.artifacts?.screenshot?.contentBase64;
      if (shot) setScreenshot(`data:image/png;base64,${shot}`);
      const xml = result?.artifacts?.hierarchy?.text;
      if (xml !== undefined) setHierarchy(xml);
      if (!result || result.status === "失败") throw new Error(result?.error || command.error || "设备命令执行失败");
      return result;
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "设备命令执行失败");
      return undefined;
    } finally {
      setBusy("");
    }
  };

  /** 把点击位置换算成设备原图像素；实时流是 0.5 缩放，必须按 naturalWidth 反算。 */
  const toDevicePoint = (event: React.MouseEvent<HTMLImageElement>) => {
    const image = event.currentTarget;
    const rect = image.getBoundingClientRect();
    const natural = frameSize.current;
    const w = natural.width || image.naturalWidth;
    const h = natural.height || image.naturalHeight;
    if (!w || !h || !rect.width || !rect.height) return null;
    return {
      x: Math.round(((event.clientX - rect.left) / rect.width) * w),
      y: Math.round(((event.clientY - rect.top) / rect.height) * h),
    };
  };

  const onImageClick = async (event: React.MouseEvent<HTMLImageElement>) => {
    const point = toDevicePoint(event);
    if (!point || !device) return;
    setSelected({ key: `point-${point.x}-${point.y}`, label: `画面坐标 ${point.x},${point.y}`, value: `${point.x},${point.y}`, clickable: true });
    // 拖动过（滑动）就不当作点击
    if (dragRef.current) { dragRef.current = null; return; }
    if (!live) return;
    setBusy("touch");
    try {
      const result = await appAutoApi.panelTouch(device.id, point.x, point.y);
      if (result.error) throw new Error(result.error);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "点击下发失败");
    } finally { setBusy(""); }
  };

  const onPointerDown = (event: React.PointerEvent<HTMLImageElement>) => {
    if (!live) return;
    const rect = event.currentTarget.getBoundingClientRect();
    dragRef.current = { x: event.clientX - rect.left, y: event.clientY - rect.top };
  };
  const onPointerUp = async (event: React.PointerEvent<HTMLImageElement>) => {
    const start = dragRef.current;
    if (!live || !device || !start) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const dx = (event.clientX - rect.left) - start.x;
    const dy = (event.clientY - rect.top) - start.y;
    // 位移小于 24px 视为点击，交给 onImageClick
    if (Math.hypot(dx, dy) < 24) return;
    const natural = frameSize.current;
    const w = natural.width || event.currentTarget.naturalWidth;
    const h = natural.height || event.currentTarget.naturalHeight;
    const sx = Math.round((start.x / rect.width) * w);
    const sy = Math.round((start.y / rect.height) * h);
    const ex = Math.round(((event.clientX - rect.left) / rect.width) * w);
    const ey = Math.round(((event.clientY - rect.top) / rect.height) * h);
    dragRef.current = null;
    setBusy("swipe");
    try {
      const result = await appAutoApi.panelSwipe(device.id, sx, sy, ex, ey, 300);
      if (result.error) throw new Error(result.error);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "滑动下发失败");
    } finally { setBusy(""); }
  };

  const pressKey = async (code: string) => {
    if (!device) return;
    setBusy(`key-${code}`); setError("");
    try {
      const result = await appAutoApi.panelKey(device.id, code);
      if (result.error) throw new Error(result.error);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "按键下发失败");
    } finally { setBusy(""); }
  };

  const addStep = (keyword: AppIrStep["keyword"], args: Record<string, string>, raw: string) => {
    setSteps((current) => [...current, {
      index: current.length + 1, keyword, args, raw, confidence: keyword === "click" || keyword === "input" ? "medium" : "high",
      note: keyword === "click" || keyword === "input" ? "坐标由设备面板采集，换分辨率后需重新采集" : "",
    }]);
  };

  const addClick = () => {
    if (!selected) return setError("请先在控件树或设备画面中选择目标");
    addStep("click", { value: selected.value, locatorStrategy: "坐标" }, `点击 ${selected.label}`);
  };
  const addInput = () => {
    if (!selected) return setError("请先选择输入框");
    addStep("input", { value: selected.value, text, locatorStrategy: "坐标" }, `在 ${selected.label} 输入 ${text}`);
  };
  const addAssert = () => {
    if (!expected.trim()) return setError("请输入断言文本");
    addStep("assert", { expected: expected.trim(), layer: "UI" }, `断言页面显示 ${expected.trim()}`);
  };
  const save = async () => {
    if (!steps.length) return setError("至少添加一个步骤");
    setBusy("save"); setError("");
    try {
      await appAutoApi.saveCase({ title: title.trim() || "设备面板生成用例", irSteps: steps, note: "Maestro 设备面板生成，需人工确认" });
      toast("Maestro 用例草稿已保存，请人工确认后执行");
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "保存失败");
    } finally { setBusy(""); }
  };

  return (
    <Modal open={!!device} title={`设备面板 · ${device?.name ?? ""}`} onClose={() => { reset(); onClose(); }} width="max-w-6xl"
      footer={<><Btn v="ghost" onClick={() => setSteps([])}>清空步骤</Btn><Btn onClick={save} loading={busy === "save"}>保存为 Maestro 草稿</Btn></>}>
      {device && <div className="grid grid-cols-[210px_1fr_290px] gap-4">
        <Card title="控件树" extra={<Tag t={`${elements.length} 个`} c="blue" dot={false} />}>
          <div className="mb-3 flex flex-wrap gap-2">
            <Btn size="sm" v="ghost" loading={busy === "screenshot"} onClick={() => send("screenshot")}>单帧截图</Btn>
            <Btn size="sm" v="ghost" loading={busy === "hierarchy"} onClick={() => send("hierarchy")}>层级</Btn>
          </div>
          <div className="max-h-[430px] space-y-1 overflow-y-auto">
            {elements.length ? elements.map((item) => <button key={item.key} onClick={() => setSelected(item)}
              className={`w-full rounded-md border px-2 py-1.5 text-left text-[11px] ${selected?.key === item.key ? "border-brand-400 bg-brand-50" : "border-transparent hover:bg-ink-50"}`}>
              <div className="truncate text-ink-800">{item.label}</div><div className="font-mono text-[10px] text-ink-400">{item.value}{item.clickable ? " · 可点击" : ""}</div>
            </button>) : <Empty text="点击“单帧截图/层级”读取当前页面" className="min-h-32 py-6" />}
          </div>
        </Card>

        <Card title="实时设备画面" extra={
          <div className="flex items-center gap-2">
            {live && <Tag t={`${frames} 帧`} c="green" dot={false} />}
            <Tag t={live ? "实时流 · 约 2 fps" : "已暂停"} c={live ? "green" : "gray"} dot={false} />
            {live
              ? <Btn size="sm" v="ghost" onClick={stopLive}>暂停</Btn>
              : <Btn size="sm" v="ghost" onClick={startLive}>开始实时</Btn>}
          </div>
        }>
          <div className="flex min-h-[430px] items-center justify-center rounded-lg border border-dashed border-line bg-ink-50 p-3">
            {screenshot ? <img src={screenshot} alt="Android 设备画面" className="max-h-[430px] max-w-full cursor-crosshair touch-none object-contain"
              draggable={false}
              onLoad={(event) => {
                frameSize.current = { width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight };
              }}
              onClick={onImageClick}
              onPointerDown={onPointerDown}
              onPointerUp={onPointerUp} />
              : <span className="text-xs text-ink-400">{live ? "正在连接实时画面…" : "点击右侧「开始实时」查看设备画面"}</span>}
          </div>
          {liveError && <div className="mt-2 rounded-md bg-rose-50 p-2 text-[11px] text-rose-700">{liveError}</div>}
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <span className="text-[11px] text-ink-500">按键</span>
            <Btn size="sm" v="ghost" loading={busy === "key-back"} onClick={() => pressKey("back")}>返回</Btn>
            <Btn size="sm" v="ghost" loading={busy === "key-home"} onClick={() => pressKey("home")}>主页</Btn>
            <Btn size="sm" v="ghost" loading={busy === "key-enter"} onClick={() => pressKey("enter")}>回车</Btn>
            <Btn size="sm" v="ghost" loading={busy === "key-app_switch"} onClick={() => pressKey("app_switch")}>任务</Btn>
          </div>
          <div className="mt-2 text-[11px] text-ink-500">
            {live
              ? "点击画面即真实点击设备；按住拖动即滑动。坐标按设备原图像素换算。"
              : "当前为静态画面，点击不会操作设备。点「开始实时」后可触控。"}
            {selected ? ` 当前选择：${selected.label}（${selected.value}）` : ""}
          </div>
        </Card>

        <Card title="生成步骤">
          <div className="space-y-3">
            <Field label="用例标题"><Input value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <Field label="输入内容"><Input value={text} onChange={(e) => setText(e.target.value)} /></Field>
            <Field label="断言文本"><Input value={expected} onChange={(e) => setExpected(e.target.value)} placeholder="页面应出现的文本" /></Field>
            <div className="grid grid-cols-3 gap-1"><Btn size="sm" v="ghost" onClick={addClick}>点击</Btn><Btn size="sm" v="ghost" onClick={addInput}>输入</Btn><Btn size="sm" v="ghost" onClick={addAssert}>断言</Btn></div>
            <div className="border-t border-ink-100 pt-3">
              <div className="mb-2 text-xs font-medium text-ink-600">App IR（{steps.length} 步）</div>
              <div className="max-h-52 space-y-2 overflow-y-auto">
                {steps.map((step) => <div key={step.index} className="rounded-md bg-ink-50 p-2 text-[11px]">
                  <div className="font-medium text-ink-800">{step.index}. {step.raw}</div><pre className="mt-1 whitespace-pre-wrap text-[10px] text-ink-500">{JSON.stringify(step.args)}</pre>
                </div>)}
                {!steps.length && <div className="text-[11px] text-ink-400">选择控件后添加点击、输入或断言。</div>}
              </div>
            </div>
            {error && <div className="rounded-md bg-rose-50 p-2 text-[11px] text-rose-700">{error}</div>}
          </div>
        </Card>
      </div>}
    </Modal>
  );
}
