import { API_BASE, del, get, getAccessToken, getActiveProjectId, patch, post, put } from "./http";
import type {
  AppCase, AppCaseRunResult, AppCompileResult, AppEngineChoice, AppGeneratePreview, AppGovernance,
  AppHealSuggestion, AppIrStep, AppPairCode, AppPanelCommand,
  AppRunningCase, AppRun, AppRunEvent, AppStartResult, AppRecording, AppSchedule, Device, FlowNode,
} from "./app-types";

/** 订阅执行事件：fetch 流可携带 Authorization 头，兼容现有鉴权方式。 */
function subscribe(runId: string, onEvent: (event: AppRunEvent) => void): () => void {
  const controller = new AbortController();
  const token = getAccessToken();
  const pid = getActiveProjectId();
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (pid) headers["X-Project-Id"] = pid;
  void fetch(`${API_BASE}/app/runs/${encodeURIComponent(runId)}/events`, {
    headers,
    credentials: "include",
    signal: controller.signal,
  }).then(async (response) => {
    if (!response.body) return;
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const chunks = buffer.split("\n\n");
      buffer = chunks.pop() ?? "";
      for (const chunk of chunks) {
        const data = chunk.split("\n").find((line) => line.startsWith("data: "));
        if (!data) continue;
        try { onEvent(JSON.parse(data.slice(6)) as AppRunEvent); } catch { /* 忽略心跳/坏包 */ }
      }
    }
  }).catch(() => { /* 关闭页面或网络中断时静默 */ });
  return () => controller.abort();
}

export const appAutoApi = {
  devices: () => get<Device[]>("/app/devices"),
  createPairCode: (name: string) => post<AppPairCode>("/app/nodes/pair-codes", { name }),
  panelCommand: (deviceId: string, type: AppPanelCommand["type"], payload: Record<string, unknown> = {}) =>
    post<AppPanelCommand>(`/app/devices/${encodeURIComponent(deviceId)}/panel/commands`, { type, payload }),
  panelCommandResult: (deviceId: string, commandId: string) =>
    get<AppPanelCommand>(`/app/devices/${encodeURIComponent(deviceId)}/panel/commands/${encodeURIComponent(commandId)}`),
  /** 执行节点（批次 5）：列表 / 优先级 / 删除 */
  nodes: () => get<{ id: string; name: string; platform: string; os: string; capabilities: string[]; status: string; priority: number; lastHeartbeat: string; deviceCount: number }[]>("/app/nodes"),
  setNodePriority: (id: string, priority: number) =>
    patch<{ id: string; priority: number }>(`/app/nodes/${encodeURIComponent(id)}/priority`, { priority }),
  deleteNode: (id: string) => del<boolean>(`/app/nodes/${encodeURIComponent(id)}`),
  toggleDevice: (id: string) => post<Device[]>(`/app/devices/${encodeURIComponent(id)}/toggle`),
  releaseDevice: (id: string) => post<Device[]>(`/app/devices/${encodeURIComponent(id)}/release`),
  flows: () => get<FlowNode[]>("/app/flows"),
  saveFlow: (nodes: FlowNode[]) => put<FlowNode[]>("/app/flows", { nodes }),
  runs: () => get<AppRun[]>("/app/runs"),
  execute: (flowName: string, device: string) => post<AppRun>("/app/runs", { flow: flowName, device }),

  /** 阶段 A：功能用例 → App IR + Appium 脚本草稿预览（不接真机、不落库） */
  generatePreview: (input: {
    caseId?: string;
    title: string;
    steps: string[];
    precondition?: string;
    expected?: string;
  }) => post<AppGeneratePreview>("/app/nl-compile", input),

  /** 阶段 B：脚本编译 + 安全扫描 + 用例入库 */
  compile: (input: { title: string; irSteps: AppIrStep[]; caseId?: string; framework?: "Maestro" | "Appium" }) =>
    post<AppCompileResult>("/app/cases/compile", input),
  cases: () => get<AppCase[]>("/app/cases"),
  runningCases: () => get<AppRunningCase[]>("/app/cases/running"),
  saveCase: (input: { title: string; irSteps: AppIrStep[]; sourceCaseId?: string; note?: string; framework?: "Maestro" | "Appium" }) =>
    post<AppCase>("/app/cases", input),
  confirmCase: (id: string) => put<AppCase>(`/app/cases/${encodeURIComponent(id)}/confirm`),
  deleteCase: (id: string) => del<{ deleted: string }>(`/app/cases/${encodeURIComponent(id)}`),
  batchGenerate: (caseIds: string[]) =>
    post<{ created: AppCase[]; skipped: { caseId: string; reason: string }[]; count: number }>(
      "/app/cases/batch-generate", { caseIds },
    ),
  /** 把项目里已有的 App 测试用例规则编译成自动化草稿（不调 LLM，可重复执行） */
  syncCases: (caseIds: string[] = []) =>
    post<{ created: AppCase[]; skipped: { caseId: string; reason: string }[]; count: number }>(
      "/app/cases/sync-from-testcases", { caseIds },
    ),

  /** 单条用例执行：草稿预览 / 真机执行（环境缺失时后端返回「无法执行」不伪造） */
  runCase: (caseId: string, input: { executeOnDevice: boolean; deviceId?: string; delayMs?: number }) =>
    post<AppCaseRunResult>(`/app/cases/${encodeURIComponent(caseId)}/run`, input),

  /** 阶段 C：带适配信息、任务联动与每步证据的正式执行 */
  startRun: (input: {
    caseId?: string; flow?: string; deviceId: string; irSteps?: AppIrStep[];
    appVersion?: string; packageName?: string; rom?: string;
    language?: string; network?: string; platformName?: string; appActivity?: string;
    /** 执行引擎：auto 按设备偏好自动判定；Maestro / Appium 为本次显式指定 */
    mode?: AppEngineChoice;
    /** Root 模式：执行前预检 + shell 步骤走 su -c + 应用数据取证 */
    root?: boolean;
    /** 执行前清空应用数据（pm clear） */
    resetAppData?: boolean;
  }) => post<AppStartResult>("/app/runs/start", input),
  /** 探测设备连接与 root 状态（available / no-root / disconnected / unknown） */
  rootProbe: (deviceId: string) =>
    get<{ udid: string; state: string; available: boolean; connected: boolean; uid: string; context: string;
      tcpdump: boolean; reason: string; deviceId: string }>(
      `/app/devices/${encodeURIComponent(deviceId)}/root`),
  /** 手动跑一次 Root 预检（关动画/常亮/解锁/禁 OTA 弹窗/补 Appium 权限） */
  rootPreflight: (deviceId: string) =>
    post<{ actions: { action: string; ok: boolean; rc: number; detail: string }[]; passed: number; total: number }>(
      `/app/devices/${encodeURIComponent(deviceId)}/root/preflight`, {}),
  /** 设备级默认引擎（auto / Maestro / Appium），影响后续自动判定 */
  setDeviceEngine: (deviceId: string, engine: AppEngineChoice) =>
    post<{ device: Device; engine: string; resolved: string; engines: Record<string, { available: boolean; reason: string }> }>(
      `/app/devices/${encodeURIComponent(deviceId)}/engine`, { engine }),
  /** 两种引擎在这台设备上的可用性与原因 */
  deviceEngines: (deviceId: string) =>
    get<{ deviceId: string; engine: string; resolved: string; engines: Record<string, { available: boolean; reason: string }> }>(
      `/app/devices/${encodeURIComponent(deviceId)}/engines`),
  subscribe,

  /** 设备面板实时画面：MJPEG 流。用 fetch 读流再转 blob URL —— <img> 无法带鉴权头。 */
  subscribeScreen: (
    deviceId: string,
    onFrame: (blobUrl: string) => void,
    onError: (message: string) => void,
  ): (() => void) => {
    const controller = new AbortController();
    const token = getAccessToken();
    const pid = getActiveProjectId();
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    if (pid) headers["X-Project-Id"] = pid;
    let lastUrl = "";
    void fetch(`${API_BASE}/app/devices/${encodeURIComponent(deviceId)}/panel/stream`, {
      headers, credentials: "include", signal: controller.signal,
    }).then(async (response) => {
      if (!response.ok || !response.body) {
        onError(`实时画面连接失败：HTTP ${response.status}`);
        return;
      }
      const reader = response.body.getReader();
      let buffer = new Uint8Array(0);
      // multipart 分片按 \r\n\r\n 切头，再按 Content-Length 取体
      const findHeaderEnd = (buf: Uint8Array) => {
        for (let i = 0; i + 3 < buf.length; i += 1) {
          if (buf[i] === 13 && buf[i + 1] === 10 && buf[i + 2] === 13 && buf[i + 3] === 10) return i;
        }
        return -1;
      };
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const merged = new Uint8Array(buffer.length + value.length);
        merged.set(buffer); merged.set(value, buffer.length);
        buffer = merged;
        while (true) {
          const headEnd = findHeaderEnd(buffer);
          if (headEnd < 0) break;
          const header = new TextDecoder().decode(buffer.subarray(0, headEnd));
          const lenMatch = header.match(/Content-Length:\s*(\d+)/i);
          const typeMatch = header.match(/Content-Type:\s*([^\r\n]+)/i);
          if (!lenMatch) { buffer = buffer.subarray(headEnd + 4); continue; }
          const len = Number(lenMatch[1]);
          const bodyStart = headEnd + 4;
          if (buffer.length < bodyStart + len) break;
          const body = buffer.subarray(bodyStart, bodyStart + len);
          buffer = buffer.subarray(bodyStart + len);
          const contentType = (typeMatch?.[1] ?? "").trim();
          if (contentType.startsWith("text/plain")) {
            onError(new TextDecoder().decode(body));
            continue;
          }
          if (lastUrl) URL.revokeObjectURL(lastUrl);
          lastUrl = URL.createObjectURL(new Blob([body], { type: contentType || "image/jpeg" }));
          onFrame(lastUrl);
        }
      }
    }).catch((exc: unknown) => {
      if (controller.signal.aborted) return;
      onError(exc instanceof Error ? exc.message : "实时画面中断");
    });
    return () => {
      controller.abort();
      if (lastUrl) URL.revokeObjectURL(lastUrl);
    };
  },

  /**
   * 设备面板高帧率实时画面：fMP4 流，浏览器 MediaSource 播放。
   *
   * 后端走 scrcpy-server 的 MediaCodec 硬编码 H.264（30fps 编码），
   * 比逐帧 screencap 的 MJPEG（约 1fps）快一个数量级。
   *
   * 协议：先收 `ASTMETA`(7) + 长度(4) + JSON（含 device/codec/width/height），
   * 之后是连续的 fMP4 分片（init segment + media segment）。
   *
   * 返回的 `stop` 用于断开流并释放设备。
   */
  subscribeLive: (
    deviceId: string,
    handlers: {
      onMeta: (meta: { device: string; codec: string; width: number; height: number }) => void;
      onError: (message: string) => void;
      onEnd?: () => void;
    },
  ): { stop: () => void; video: HTMLVideoElement } => {
    const controller = new AbortController();
    const token = getAccessToken();
    const pid = getActiveProjectId();
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    if (pid) headers["X-Project-Id"] = pid;

    const video = document.createElement("video");
    video.muted = true;
    video.autoplay = true;
    video.playsInline = true;

    let mediaSource: MediaSource | null = null;
    let sourceBuffer: SourceBuffer | null = null;
    const pending: ArrayBuffer[] = [];
    let metaDone = false;
    let headBuf = new Uint8Array(0);
    let stopped = false;

    const flush = () => {
      if (!sourceBuffer || sourceBuffer.updating || !pending.length) return;
      try {
        sourceBuffer.appendBuffer(pending.shift() as ArrayBuffer);
      } catch {
        /* append 失败时丢弃这一片，避免整条流中断 */
      }
    };

    const attach = (mime: string) => {
      mediaSource = new MediaSource();
      video.src = URL.createObjectURL(mediaSource);
      mediaSource.addEventListener("sourceopen", () => {
        try {
          sourceBuffer = mediaSource!.addSourceBuffer(mime);
        } catch (exc) {
          handlers.onError(`浏览器不支持该编码：${exc instanceof Error ? exc.message : mime}`);
          return;
        }
        sourceBuffer.mode = "segments";
        sourceBuffer.addEventListener("updateend", () => {
          flush();
          // 落后太多就跳到最新位置，避免延迟越积越大
          if (video.buffered.length) {
            const end = video.buffered.end(video.buffered.length - 1);
            if (end - video.currentTime > 2) video.currentTime = end - 0.2;
          }
        });
        flush();
      });
    };

    void fetch(`${API_BASE}/app/devices/${encodeURIComponent(deviceId)}/panel/live`, {
      headers, credentials: "include", signal: controller.signal,
    }).then(async (response) => {
      if (!response.ok || !response.body) {
        const text = await response.text().catch(() => "");
        handlers.onError(`实时画面连接失败：HTTP ${response.status}${text ? ` ${text.slice(0, 120)}` : ""}`);
        return;
      }
      const reader = response.body.getReader();
      while (true) {
        const { done, value } = await reader.read();
        if (done || stopped) break;
        if (!metaDone) {
          const merged = new Uint8Array(headBuf.length + value.length);
          merged.set(headBuf); merged.set(value, headBuf.length);
          headBuf = merged;
          if (headBuf.length >= 11) {
            const magic = new TextDecoder().decode(headBuf.subarray(0, 7));
            if (magic !== "ASTMETA") {
              // 后端在 session 起不来时直接吐 JSON 错误
              handlers.onError(new TextDecoder().decode(headBuf).slice(0, 200));
              return;
            }
            const len = new DataView(headBuf.buffer, headBuf.byteOffset + 7, 4).getUint32(0);
            if (headBuf.length >= 11 + len) {
              const meta = JSON.parse(new TextDecoder().decode(headBuf.subarray(11, 11 + len)));
              handlers.onMeta(meta);
              // avc1.<profile><compat><level>：后端 avcC 里已带，这里从 meta 推
              const mime = 'video/mp4; codecs="avc1.640020"';
              if (!MediaSource.isTypeSupported(mime)) {
                handlers.onError(`浏览器不支持 ${mime}`);
                return;
              }
              attach(mime);
              metaDone = true;
              const rest = headBuf.subarray(11 + len);
              if (rest.length) {
                pending.push(rest.buffer.slice(rest.byteOffset, rest.byteOffset + rest.byteLength) as ArrayBuffer);
                flush();
              }
              headBuf = new Uint8Array(0);
            }
          }
          continue;
        }
        pending.push(value.buffer.slice(value.byteOffset, value.byteOffset + value.byteLength) as ArrayBuffer);
        flush();
      }
      handlers.onEnd?.();
    }).catch((exc: unknown) => {
      if (controller.signal.aborted) return;
      handlers.onError(exc instanceof Error ? exc.message : "实时画面中断");
    });

    return {
      stop: () => {
        stopped = true;
        controller.abort();
        try {
          if (mediaSource && mediaSource.readyState === "open") mediaSource.endOfStream();
        } catch { /* 已经关闭 */ }
        video.src = "";
        video.remove();
      },
      video,
    };
  },
  panelTouch: (deviceId: string, x: number, y: number) =>
    post<{ commandId: string; status: string; error: string }>(
      `/app/devices/${encodeURIComponent(deviceId)}/panel/touch`, { x, y }),
  panelInput: (deviceId: string, x: number, y: number, text: string) =>
    post<{ commandId: string; status: string; error: string }>(
      `/app/devices/${encodeURIComponent(deviceId)}/panel/input`, { x, y, text }),
  panelSwipe: (deviceId: string, fromX: number, fromY: number, toX: number, toY: number, durationMs = 300) =>
    post<{ commandId: string; status: string; error: string }>(
      `/app/devices/${encodeURIComponent(deviceId)}/panel/swipe`, { fromX, fromY, toX, toY, durationMs }),
  panelKey: (deviceId: string, code: string) =>
    post<{ commandId: string; status: string; error: string }>(
      `/app/devices/${encodeURIComponent(deviceId)}/panel/key`, { code }),

  /** 阶段 D：治理 */
  governance: () => get<AppGovernance>("/app/governance"),
  saveBaseline: (input: {
    caseId: string; title?: string; runId: string; stepIndex?: number;
    tolerance?: number; ignoreRegions?: string;
  }) => post<{ id: string }>("/app/governance/baseline", input),
  heal: (input: { runId: string; stepIndex: number }) =>
    post<AppHealSuggestion>("/app/governance/heal", input),
  /** 人工确认后把自愈候选定位写回用例并重编译脚本 */
  healApply: (input: { runId: string; stepIndex: number; caseId: string; locator: string; locatorStrategy?: string }) =>
    post<{ caseId: string; stepIndex: number; oldLocator: string; newLocator: string; applied: boolean }>(
      "/app/governance/heal/apply", input),
  setCategory: (input: { runId: string; category: string; stepIndex?: number }) =>
    post<AppRun>("/app/governance/failure-category", input),
  /** 批量执行：多设备并行，每台设备按序跑分给它的用例 */
  startBatch: (input: { caseIds: string[]; deviceIds?: string[]; mode?: AppEngineChoice; root?: boolean; resetAppData?: boolean }) =>
    post<{ id: string; status: string; items: { caseId: string; datasetIndex?: number | null; label?: string; status: string; runId: string; deviceId: string; note: string }[] }>(
      "/app/runs/batch", input),
  batch: (batchId: string) =>
    get<{ id: string; status: string; items: { caseId: string; datasetIndex?: number | null; label?: string; status: string; runId: string; deviceId: string; note: string }[] }>(
      `/app/batches/${encodeURIComponent(batchId)}`),
  /** 保存用例数据集（数据驱动） */
  saveDatasets: (caseId: string, datasets: { name?: string; values: Record<string, string> }[]) =>
    put<AppCase>(`/app/cases/${encodeURIComponent(caseId)}/datasets`, { datasets }),
  /** 定时回归 */
  schedules: () => get<AppSchedule[]>("/app/schedules"),
  createSchedule: (input: { name?: string; cron: string; caseIds: string[]; deviceId?: string; mode?: AppEngineChoice; root?: boolean; resetAppData?: boolean }) =>
    post<AppSchedule>("/app/schedules", input),
  deleteSchedule: (id: string) => del<{ deleted: string }>(`/app/schedules/${encodeURIComponent(id)}`),
  /** 设备面板录制 */
  startRecording: (deviceId: string, name?: string) =>
    post<AppRecording>("/app/recordings/start", { deviceId, name: name || "设备面板录制" }),
  stopRecording: (id: string) => post<AppRecording>(`/app/recordings/${encodeURIComponent(id)}/stop`, {}),
  recordingToCase: (id: string, input: { title?: string; packageName?: string }) =>
    post<{ case?: AppCase; irSteps: unknown[] }>(`/app/recordings/${encodeURIComponent(id)}/to-case`, input),
};
