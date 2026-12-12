import { API_BASE, del, get, getAccessToken, getActiveProjectId, patch, post, put } from "./http";
import type {
  AppCase, AppCaseRunResult, AppCompileResult, AppGeneratePreview, AppGovernance,
  AppHealSuggestion, AppIrStep, AppPairCode, AppPanelCommand,
  AppRunningCase, AppRun, AppRunEvent, AppStartResult, Device, FlowNode,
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
  }) => post<AppStartResult>("/app/runs/start", input),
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
  setCategory: (input: { runId: string; category: string; stepIndex?: number }) =>
    post<AppRun>("/app/governance/failure-category", input),
};
