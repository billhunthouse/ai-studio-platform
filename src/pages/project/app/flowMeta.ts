import type { AppIrKeyword, FlowAssertLayer, FlowLocatorStrategy, FlowNode } from "@/api/app-types";

/** UI Flow 画布节点类型 → 颜色（左栏步骤库与节点卡头用）。 */
export const NODE_TYPES: [string, string][] = [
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

/** 新增节点时的默认参数（新增后用户在右侧面板改）。 */
export const DEFAULT_PARAMS: Record<string, Record<string, string>> = {
  "启动 App": { package: "com.demo.member", wait: "1500" },
  点击: { value: "id=mine_tab" },
  输入: { value: "id=phone_input", text: "13800000000" },
  滑动: { from: "540,1900", to: "540,600" },
  等待: { ms: "1000" },
  图像识别: { template: "icon.png", threshold: "0.9" },
  断言: { expected: "会员昵称", actual: "" },
  截图: { filename: "step.png" },
  人工核对: { note: "请人工补全步骤" },
};

/** 右侧「节点配置」面板按节点类型渲染的字段。 */
export const FIELDS: Record<string, { key: string; label: string; hint?: string }[]> = {
  "启动 App": [{ key: "package", label: "包名" }, { key: "wait", label: "等待启动(ms)" }],
  点击: [{ key: "value", label: "定位表达式", hint: "语义 id=...；图像 template=...；坐标 x=..., y=..." }],
  输入: [{ key: "value", label: "定位表达式" }, { key: "text", label: "输入文本" }],
  滑动: [{ key: "from", label: "起点 x,y" }, { key: "to", label: "终点 x,y" }],
  等待: [{ key: "ms", label: "等待时长(ms)" }],
  图像识别: [{ key: "template", label: "模板文件" }, { key: "threshold", label: "匹配阈值" }],
  断言: [{ key: "expected", label: "期望值" }, { key: "actual", label: "实际值（可后补）" }],
  截图: [{ key: "filename", label: "文件名" }],
  人工核对: [{ key: "note", label: "核对说明", hint: "抽象步骤需人工明确页面元素与操作" }],
};

export const LOCATOR_OPTIONS: FlowLocatorStrategy[] = ["语义定位", "图像识别", "坐标"];
export const ASSERT_OPTIONS: FlowAssertLayer[] = ["UI", "接口/DB", "埋点/日志"];
export const LOCATOR_TYPES = ["点击", "输入", "滑动"];

/** 画布节点类型 → App IR 关键字。试运行要走正式执行入口，不能把中文类型直接当 keyword。 */
export const NODE_TO_IR_KEYWORD: Record<string, AppIrKeyword> = {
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

export const stringifyConfig = (n: FlowNode) => {
  const params = n.params;
  if (!params || Object.keys(params).length === 0) return n.config;
  return Object.entries(params).map(([k, v]) => `${k}=${v}`).join(", ");
};

export const makeNode = (type: string): FlowNode => {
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
