/** App 自动化专用类型：独立文件，避免与其他任务的 types.ts 改动互相覆盖。 */

/* ============ 资源与流程（P0） ============ */
export type DeviceKind = "真机" | "模拟器" | "云测机器";

export interface Device {
  id: string;
  name: string;
  os: string;
  resolution: string;
  status: string;
  occupancy: string;
  kind?: DeviceKind;
  group?: string;
  platformName?: string;
  automationName?: string;
  executor?: "maestro-local" | "appium" | "simulated";
  nodeId?: string;
  udid?: string;
  serverUrl?: string;
  cloudProvider?: string;
  lastHeartbeat?: string;
  currentRun?: string;
  remaining?: string;
  battery?: number;
  remark?: string;
  /** 设备默认执行引擎：auto / Maestro / Appium（后端 /app/devices 下发） */
  engine?: AppEngineChoice;
  /** 当前自动判定落到哪个引擎 */
  resolvedEngine?: string;
  /** 两种引擎在这台设备上是否可用 */
  engines?: Record<string, boolean>;
  /** 不可用的原因（按引擎名） */
  engineReasons?: Record<string, string>;
  /** 设备是否有可用 root（su -c id 返回 uid=0） */
  rootAvailable?: boolean;
  /** adb 是否看得到这台设备（USB 连接 / 模拟器在线） */
  adbConnected?: boolean;
  /** 连接 + root 综合状态：available / no-root / disconnected / unknown */
  rootState?: "available" | "no-root" | "disconnected" | "unknown";
  /** rootState 对应的原因说明 */
  rootReason?: string;
  /** 平台自带演示设备（没有 nodeId，点执行跑不起来） */
  isDemo?: boolean;
  /** 设备来源：node / emulator / cloud / demo */
  source?: string;
}

/** 执行引擎选择：auto 跟随设备偏好，Maestro / Appium 为本次显式指定 */
export type AppEngineChoice = "auto" | "Maestro" | "Appium";

export type FlowLocatorStrategy = "语义定位" | "图像识别" | "坐标";
export type FlowAssertLayer = "UI" | "接口/DB" | "埋点/日志";

export interface FlowNode {
  id: string;
  type: string;
  label: string;
  config: string;
  params?: Record<string, string>;
  locatorStrategy?: FlowLocatorStrategy;
  assertionLayer?: FlowAssertLayer;
  timeoutMs?: number;
  retry?: number;
  confidence?: "high" | "medium" | "low";
  note?: string;
}

export interface AppRunStep {
  index: number;
  name: string;
  type: string;
  status: "通过" | "失败" | "跳过";
  duration: string;
  /** 单条用例执行返回的原始步骤描述 / 执行详情 */
  raw?: string;
  detail?: string;
  keyword?: string;
  locator?: string;
  assertion?: string;
  note?: string;
  screenshotUrl?: string;
  hierarchyUrl?: string;
  logUrl?: string;
  traceUrl?: string;
  failureCategory?: string;
  healSuggestion?: string;
  /** 步骤实际尝试次数（>1 表示发生过重试） */
  attempts?: number;
  /** 视觉基线比对结果（仅当该用例该步骤保存过基线时存在） */
  baseline?: {
    baselineId?: string;
    matched?: boolean;
    diffPercent?: number;
    allowedPercent?: number;
    note?: string;
    diffUrl?: string;
    skipped?: boolean;
    error?: string;
  };
}

export interface AppRunEvidence {
  screenshots?: string[];
  video?: string;
  videoUrl?: string;
  /** 没录到视频时的原因 */
  videoNote?: string;
  hierarchy?: string[];
  deviceLog?: string;
  trace?: string;
  note?: string;
  adapter?: string;
  compatibility?: AppCompatSnapshot;
  /** Root 模式证据：是否生效、预检逐项、应用数据清单 */
  root?: {
    requested?: boolean;
    effective?: boolean;
    uid?: string;
    context?: string;
    tcpdump?: boolean;
    reason?: string;
    preflight?: { action: string; ok: boolean; rc: number; detail?: string }[];
    appData?: string;
  };
  /** Root 抓包结果 */
  network?: { pcapUrl?: string; note?: string; tcpdump?: boolean };
  /** 执行前清应用数据的结果说明 */
  resetAppData?: string;
}

export interface AppCompatSnapshot {
  os: string;
  resolution: string;
  rom: string;
  language: string;
  network: string;
  appVersion: string;
  packageName: string;
  strategy: string;
  fallbackReason?: string;
}

/** 正在排队或执行中的用例，用于阻止重复提交并定位进度面板 */
export interface AppRunningCase {
  caseId: string;
  runId: string;
  taskId: string;
  status: string;
  name: string;
}

export interface AppRun {
  id: string;
  flow: string;
  device: string;
  result: string;
  time: string;
  /** 历史记录可能缺失耗时（例如环境未就绪即结束的执行），前端按「—」展示。 */
  duration?: string | null;
  caseId?: string;
  deviceId?: string;
  irSteps?: AppIrStep[];
  kind?: "单条" | "批次";
  caseCount?: number;
  passRate?: string;
  operator?: string;
  failureCategory?: string;
  status?: string;
  progress?: number;
  taskId?: string;
  flaky?: boolean;
  steps?: AppRunStep[];
  evidence?: AppRunEvidence;
  /** Root 模式是否实际生效（执行后由后端回写） */
  rootMode?: boolean;
  /** 执行前是否清空了应用数据 */
  resetAppData?: boolean;
}

/* ============ 阶段 A：功能用例生成预览 ============ */
export type AppIrKeyword =
  | "launch" | "click" | "input" | "swipe" | "wait"
  | "image" | "assert" | "assert_not_visible" | "screenshot" | "design_check" | "shell";

export type AppIrConfidence = "high" | "medium" | "low";

export interface AppIrStep {
  index: number;
  raw: string;
  keyword: AppIrKeyword;
  args: Record<string, string>;
  confidence: AppIrConfidence;
  note?: string;
}

export interface AppGeneratePreview {
  caseId?: string;
  title: string;
  engine: "llm" | "rules" | "none";
  irSteps: AppIrStep[];
  warnings: string[];
  script: string;
  framework?: "Maestro" | "Appium";
}

/* ============ 执行器环境探测与单条执行 ============ */
export interface AppEnvCheck {
  key: string;
  label: string;
  ok: boolean;
  hint: string;
}
export interface AppEnvironment {
  ready: boolean;
  checks: AppEnvCheck[];
  serverUrl: string;
  adbPath: string;
  devicesOnline: number;
  reason: string;
}
export interface AppCaseRunResult {
  caseId: string;
  runId?: string;
  verdict: "通过" | "失败" | "无法执行" | "草稿";
  detail?: string;
  environment?: AppEnvironment;
  preview?: AppGeneratePreview;
  steps?: AppRunStep[];
  caps?: Record<string, unknown>;
  device?: Device;
}

/* ============ 阶段 B：脚本编译与用例入库 ============ */
export interface AppScanFinding {
  rule: string;
  severity: "high" | "medium";
  line: number;
  message: string;
  excerpt: string;
}

export interface AppScanReport {
  verdict: "passed" | "warned" | "blocked";
  findings: AppScanFinding[];
  stats: { high: number; medium: number };
}

export interface AppCompileResult {
  title: string;
  framework: "Maestro" | "Appium" | "Airtest兜底";
  script: string;
  scan: AppScanReport;
  warnings: string[];
}

export interface AppCase {
  id: string;
  title: string;
  sourceCaseId?: string;
  irSteps: AppIrStep[];
  script: string;
  framework: string;
  scan: AppScanReport;
  status: "草稿" | "已确认" | "已隔离";
  note?: string;
  flaky?: boolean;
  createdAt?: string;
  updatedAt?: string;
  /** 数据驱动（参数化）数据集：步骤里用 {{变量名}} 引用 */
  datasets?: { name?: string; values: Record<string, string> }[];
}

/** App 定时回归任务（cron 5 段） */
export interface AppSchedule {
  id: string;
  name: string;
  cron: string;
  caseIds: string[];
  deviceId: string;
  mode?: string;
  root?: boolean;
  resetAppData?: boolean;
  enabled: boolean;
  lastScheduleAt?: string;
  lastTriggeredAt?: string;
  lastFinishedAt?: string;
  lastResults?: { caseId: string; runId?: string; result: string }[];
  createdAt?: string;
}

/** 设备面板录制会话 */
export interface AppRecording {
  id: string;
  deviceId: string;
  name: string;
  status: "录制中" | "已停止";
  steps: Record<string, unknown>[];
  startedAt?: string;
  stoppedAt?: string;
  stepCount?: number;
  caseId?: string;
}

/* ============ 阶段 C：执行与 SSE ============ */
export interface AppRunEvent {
  type: "start" | "step" | "log" | "done" | "error" | "heartbeat";
  runId: string;
  message?: string;
  step?: AppRunStep;
  progress?: number;
  run?: AppRun;
  at?: string;
}

export interface AppStartResult {
  run: AppRun;
  taskId: string;
  adapter: string;
}

/* ============ 阶段 D：治理 ============ */
export interface AppCompatCell {
  key: string;
  label: string;
  devices: number;
  runs: number;
  passed: number;
  failed: number;
  covered: boolean;
}

export interface AppFailureStat {
  category: string;
  count: number;
  owner: string;
}

export interface AppFlakyItem {
  caseId: string;
  title: string;
  flips: number;
  isolated: boolean;
  lastResults: string[];
}

export interface AppBaseline {
  id: string;
  caseId: string;
  title: string;
  device: string;
  resolution: string;
  screenshotUrl: string;
  hash: string;
  tolerance: number;
  ignoreRegions: string;
  createdAt: string;
}

export interface AppHealSuggestion {
  stepIndex: number;
  reason: string;
  candidates: { strategy: string; value: string; confidence: number }[];
  applied: boolean;
}

export interface AppGovernance {
  matrix: AppCompatCell[];
  failures: AppFailureStat[];
  flaky: AppFlakyItem[];
  baselines: AppBaseline[];
  total: { cases: number; runs: number; passed: number; failed: number; flaky: number };
}

/* ============ Maestro 本地节点与设备面板 ============ */
export interface AppPairCode {
  code: string;
  expiresInSeconds: number;
  name: string;
}

export interface AppLocalNodePair {
  nodeId: string;
  token: string;
  device: Device;
}

export interface AppPanelCommand {
  id: string;
  nodeId: string;
  deviceId: string;
  projectId: string;
  type: "screenshot" | "hierarchy" | "click" | "input" | "assert";
  payload: Record<string, unknown>;
  status: "排队中" | "执行中" | "已完成" | "超时";
  result?: {
    status: "通过" | "失败";
    error: string;
    durationMs?: number;
    artifacts?: {
      screenshot?: { name: string; contentBase64: string };
      hierarchy?: { text: string };
      log?: { text: string };
    };
  };
  error?: string;
}
