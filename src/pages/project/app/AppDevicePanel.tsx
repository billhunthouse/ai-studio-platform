import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { appAutoApi } from "@/api";
import type { AppIrStep, AppPanelCommand, AppRecording, Device } from "@/api/app-types";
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
 * 设备面板：实时画面（fMP4 + MSE）+ 触控 + 控件树 + 生成用例。
 *
 * 实时画面走 `subscribeLive`：后端用 scrcpy-server 的 MediaCodec 硬编码 H.264，
 * 前端用 MediaSource 播放，实测 30fps 编码、画面流畅（readyState=4）。
 * 这是「像 scrcpy 一样看手机」的方案，不是逐帧截图。
 *
 * 为什么不是 scrcpy 直连：平台是「本地节点助手外连」架构，浏览器在远端，
 * 拿不到设备的 adb 端口。所以由后端代取码流、封装成 fMP4 再推给浏览器。
 * 要 0 延迟直接用 scrcpy 桌面客户端。
 */
export function AppDevicePanel({ device, onClose }: { device: Device | null; onClose: () => void }) {
  const { toast } = useApp();
  const [screenshot, setScreenshot] = useState("");
  const [live, setLive] = useState(false);
  const [liveError, setLiveError] = useState("");
  const [liveMeta, setLiveMeta] = useState<{ device: string; codec: string; width: number; height: number } | null>(null);
  const [frames, setFrames] = useState(0);
  const [hierarchy, setHierarchy] = useState("");
  const [selected, setSelected] = useState<ElementNode | null>(null);
  const [steps, setSteps] = useState<AppIrStep[]>([]);
  const [title, setTitle] = useState("设备面板生成用例");
  const [text, setText] = useState("{{TEST_VALUE}}");
  const [expected, setExpected] = useState("");
  const [busy, setBusy] = useState("");
  const [recording, setRecording] = useState<AppRecording | null>(null);
  const [error, setError] = useState("");
  const frameSize = useRef<FrameSize>({ width: 0, height: 0 });
  const stopRef = useRef<null | (() => void)>(null);
  const videoHost = useRef<HTMLDivElement>(null);
  const dragRef = useRef<{ x: number; y: number } | null>(null);

  const elements = useMemo(() => parseHierarchy(hierarchy), [hierarchy]);
  const reset = () => {
    stopRef.current?.(); stopRef.current = null;
    setLive(false); setScreenshot(""); setHierarchy(""); setSelected(null);
    setSteps([]); setError(""); setLiveError(""); setFrames(0); setLiveMeta(null);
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
    setLiveError(""); setFrames(0); setLive(true); setLiveMeta(null);
    const sub = appAutoApi.subscribeLive(device.id, {
      onMeta: (meta) => {
        setLiveMeta(meta);
        // 视频元素由 subscribeLive 创建，挂到占位容器里
        if (videoHost.current) {
          videoHost.current.innerHTML = "";
          sub.video.className = "max-h-[430px] w-full cursor-crosshair touch-none rounded-lg object-contain";
          videoHost.current.appendChild(sub.video);
          void sub.video.play().catch(() => { /* 自动播放被拦时用户点一下即可 */ });
        }
      },
      onError: (message) => setLiveError(message),
      onEnd: () => setLive(false),
    });
    stopRef.current = () => sub.stop();
    // 帧计数用于展示流是否在跑（video 的 currentTime 在动就说明有画面）
    const timer = window.setInterval(() => {
      const v = videoHost.current?.querySelector("video");
      if (v && v.currentTime > 0) setFrames((n) => n + 1);
    }, 1000);
    const prev = stopRef.current;
    stopRef.current = () => { window.clearInterval(timer); prev?.(); };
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

  /** 把点击位置换算成设备原图像素；视频是缩放显示，必须按 videoWidth 反算。 */
  const toDevicePoint = (event: React.MouseEvent<HTMLElement>) => {
    const el = event.currentTarget;
    const rect = el.getBoundingClientRect();
    const meta = liveMeta;
    const w = meta?.width || 0;
    const h = meta?.height || 0;
    if (!w || !h || !rect.width || !rect.height) return null;
    return {
      x: Math.round(((event.clientX - rect.left) / rect.width) * w),
      y: Math.round(((event.clientY - rect.top) / rect.height) * h),
    };
  };

  const onScreenClick = async (event: React.MouseEvent<HTMLElement>) => {
    const point = toDevicePoint(event);
    if (!point || !device) return;
    setSelected({ key: `point-${point.x}-${point.y}`, label: `画面坐标 ${point.x},${point.y}`, value: `${point.x},${point.y}`, clickable: true });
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

  const onPointerDown = (event: React.PointerEvent<HTMLElement>) => {
    if (!live) return;
    const rect = event.currentTarget.getBoundingClientRect();
    dragRef.current = { x: event.clientX - rect.left, y: event.clientY - rect.top };
  };
  const onPointerUp = async (event: React.PointerEvent<HTMLElement>) => {
    const start = dragRef.current;
    if (!live || !device || !start) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const dx = (event.clientX - rect.left) - start.x;
    const dy = (event.clientY - rect.top) - start.y;
    if (Math.hypot(dx, dy) < 24) return;
    const w = liveMeta?.width || 0;
    const h = liveMeta?.height || 0;
    if (!w || !h) return;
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
      await appAutoApi.saveCase({ title: title.trim() || "设备面板生成用例", irSteps: steps, framework: "Appium", note: "Appium 设备面板生成，需人工确认" });
      toast("Appium 用例草稿已保存，请人工确认后执行");
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "保存失败");
    } finally { setBusy(""); }
  };

  /** 录制：开始后在实时画面上点击/输入/滑动，每一步按当时的层级解析成语义定位，停止后生成 Appium 草稿用例 */
  const startRec = async () => {
    if (!device) return;
    setBusy("rec"); setError("");
    try {
      const rec = await appAutoApi.startRecording(device.id, `${device.name} 录制`);
      setRecording(rec);
      toast("录制中：在实时画面上操作，完成后点「停止录制并生成用例」");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "开始录制失败");
    } finally { setBusy(""); }
  };
  const stopRec = async () => {
    if (!recording) return;
    setBusy("rec"); setError("");
    try {
      const stopped = await appAutoApi.stopRecording(recording.id);
      setRecording(null);
      if (!stopped.steps?.length) { toast("录制里没有步骤"); return; }
      const res = await appAutoApi.recordingToCase(recording.id, { title: `${device?.name ?? "设备"} 录制用例` });
      toast(`已生成 Appium 草稿用例 ${res.case?.id ?? ""}（${stopped.steps.length} 步），请到用例库确认`);
      onClose();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "停止录制失败");
    } finally { setBusy(""); }
  };

  return (
    <Modal open={!!device} title={`设备面板 · ${device?.name ?? ""}`} onClose={() => { reset(); onClose(); }} width="max-w-6xl"
      footer={<>
        <Btn v="ghost" onClick={() => setSteps([])}>清空步骤</Btn>
        {recording
          ? <Btn v="danger" loading={busy === "rec"} onClick={() => void stopRec()}>停止录制并生成用例</Btn>
          : <Btn v="secondary" loading={busy === "rec"} onClick={() => void startRec()}>开始录制</Btn>}
        <Btn onClick={save} loading={busy === "save"}>保存为 Appium 草稿</Btn>
      </>}>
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
            {liveMeta && <Tag t={`${liveMeta.width}×${liveMeta.height}`} c="blue" dot={false} />}
            <Tag t={live ? `实时流 · ${liveMeta?.codec ?? ""}` : "已暂停"} c={live ? "green" : "gray"} dot={false} />
            {live
              ? <Btn size="sm" v="ghost" onClick={stopLive}>暂停</Btn>
              : <Btn size="sm" v="ghost" onClick={startLive}>开始实时</Btn>}
          </div>
        }>
          <div className="flex min-h-[430px] items-center justify-center rounded-lg border border-dashed border-line bg-ink-50 p-3"
            onClick={onScreenClick} onPointerDown={onPointerDown} onPointerUp={onPointerUp}>
            {live ? <div ref={videoHost} className="w-full" />
              : screenshot
                ? <img src={screenshot} alt="Android 设备画面" className="max-h-[430px] max-w-full object-contain" />
                : <span className="text-xs text-ink-400">点「开始实时」查看设备画面（scrcpy H.264 硬编码）</span>}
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
