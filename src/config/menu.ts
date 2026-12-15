import type { Layer } from "@/api/types";
import { DEFAULT_REQUIREMENT_ID } from "./constants";

export type MenuTab = { label: string; path: string; hidden?: boolean };
export type MenuItem = { key: string; label: string; tabs: MenuTab[] };

export const MENUS: Record<Layer, MenuItem[]> = {
  global: [
    { key: "dashboard", label: "工作台", tabs: [{ label: "概览", path: "dashboard" }] },
    { key: "skills", label: "技能市场", tabs: [{ label: "技能市场", path: "skills/market" }, { label: "MCP 市场", path: "skills/mcp-market" }, { label: "技能列表", path: "skills/list" }, { label: "MCP 工具", path: "skills/mcp" }, { label: "Agent 管理", path: "skills/agents" }, { label: "内置 Skills", path: "skills/builtin" }] },
    { key: "security", label: "安全扫描", tabs: [{ label: "扫描报告", path: "security/scans" }, { label: "WeKnora 知识源", path: "weknora" }, { label: "内网文件传输", path: "fileshare" }] },
    { key: "mcp", label: "MCP 服务", tabs: [{ label: "服务列表", path: "mcp" }] },
    { key: "team", label: "团队管理", tabs: [{ label: "成员列表", path: "team/members" }, { label: "角色权限", path: "team/roles" }, { label: "项目分配", path: "team/assignments" }] },
    { key: "profile", label: "个人中心", tabs: [{ label: "个人信息", path: "profile/info" }, { label: "模型配置", path: "profile/llm" }, { label: "安全设置", path: "profile/security" }, { label: "我的资产", path: "profile/assets" }, { label: "API Key", path: "profile/keys" }] },
  ],
  project: [
    { key: "overview", label: "项目概览", tabs: [{ label: "概览", path: "overview" }] },
    { key: "requirements", label: "需求管理", tabs: [{ label: "需求工作台", path: "requirements-workbench" }, { label: "需求列表", path: "requirements" }, { label: "需求覆盖率", path: "requirements-coverage" }, { label: "回归计划", path: "requirements-regression" }, { label: "需求详情", path: "requirements/:rid", hidden: true }] },
    { key: "trace", label: "需求追踪", tabs: [
      { label: "追踪总览", path: "trace" },
      { label: "全景矩阵", path: "trace/panorama" },
      { label: "系统拓扑", path: "trace/topology" },
      { label: "图谱画布", path: "trace/graph" },
      { label: "变更影响", path: "trace/impact" },
      { label: "版本治理", path: "trace/releases" },
      { label: "调用链", path: "trace/callgraph" },
      { label: "文件", path: "trace/files" },
      { label: "热点", path: "trace/hotspots" },
      { label: "代码依赖图", path: "trace/galaxy" },
      { label: "安全扫描", path: "trace/security" },
      { label: "实体详情", path: "trace/entity", hidden: true },
    ] },
    { key: "testcases", label: "测试用例", tabs: [{ label: "用例列表", path: "testcases" }, { label: "生成用例", path: "testcases/generate" }, { label: "用例评审", path: "testcases/review" }, { label: "最小 POC", path: "testcases/poc" }] },
    { key: "api", label: "API 测试", tabs: [{ label: "接口来源", path: "api/sources" }, { label: "接口管理", path: "api" }, { label: "接口版本", path: "api/versions" }, { label: "接口用例", path: "api/cases" }, { label: "场景用例", path: "api/scenarios" }, { label: "调试面板", path: "api/debug" }, { label: "套件与定时任务", path: "api/suites" }, { label: "执行记录", path: "api/reports" }, { label: "代码覆盖率", path: "api/coverage" }] },
    { key: "webui", label: "WebUI 自动化", tabs: [{ label: "Web 用例", path: "webui/cases" }, { label: "用例脚本", path: "webui/scripts" }, { label: "执行记录", path: "webui/runs" }, { label: "批次详情", path: "webui/runs/:runId", hidden: true }, { label: "绑定体检", path: "webui/bindings" }, { label: "录制回放", path: "webui/recorder" }, { label: "元素库", path: "webui" }, { label: "前端覆盖率", path: "webui/coverage" }, { label: "登录态", path: "webui/auth-states" }] },
    { key: "unit", label: "单元测试", tabs: [
      { label: "单元测试", path: "unit" },
      { label: "运行记录", path: "unit/runs" },
    ] },
    { key: "mp", label: "小程序测试", tabs: [
      { label: "小程序测试", path: "mp" },
    ] },
    // 执行记录已合并进「自动化用例」单页联动；保留 hidden 页签让旧的 /app/runs 链接仍能正确解析面包屑并重定向。
    { key: "app", label: "App 自动化", tabs: [{ label: "设备管理", path: "app" }, { label: "UI Flow 编排", path: "app/flow" }, { label: "自动化用例", path: "app/cases" }, { label: "执行记录", path: "app/runs", hidden: true }, { label: "治理看板", path: "app/governance" }] },
    { key: "perf", label: "性能测试", tabs: [{ label: "压测概览", path: "perf" }, { label: "压测场景", path: "perf/scenarios" }, { label: "执行记录", path: "perf/runs" }, { label: "压测节点", path: "perf/nodes" }, { label: "请求性能监控", path: "perf/requests" }, { label: "压测场景编辑", path: "perf/scenarios/:sid", hidden: true }, { label: "执行详情", path: "perf/runs/:runId", hidden: true }] },
    { key: "ai", label: "助手", tabs: [{ label: "对话助手", path: "ai/chat" }, { label: "工作流编排器", path: "ai/workflow" }] },
    { key: "flow", label: "流程规范", tabs: [{ label: "流程模板", path: "flow/templates" }, { label: "运行记录", path: "flow/runs" }, { label: "体系看板", path: "flow/dashboard" }] },
    { key: "knowledge", label: "知识库", tabs: [{ label: "知识库列表", path: "knowledge" }, { label: "文档管理", path: "knowledge/documents" }, { label: "召回与评测", path: "knowledge/recall" }, { label: "矛盾检测", path: "knowledge/contradictions" }] },
    { key: "repos", label: "仓库接入", tabs: [{ label: "仓库列表", path: "repos" }, { label: "导入流水线", path: "repos/import" }] },
    { key: "data", label: "数据工厂", tabs: [{ label: "工具箱", path: "data-factory/tools" }, { label: "变量函数", path: "data-factory/functions" }, { label: "AI 造数", path: "data-factory/ai" }, { label: "环境台账", path: "data-factory/envs" }, { label: "造数模板", path: "data-factory/templates" }, { label: "造数任务", path: "data-factory/tasks" }, { label: "数据产出", path: "data-factory/datasets" }] },
    { key: "tasks", label: "任务与报告", tabs: [{ label: "任务列表", path: "tasks" }, { label: "缺陷管理", path: "tasks/defects" }, { label: "禅道缺陷看板", path: "tasks/zentao-defects" }, { label: "Agent 评测", path: "tasks/agent-eval" }, { label: "自动化报告", path: "tasks/automation-reports" }, { label: "版本对比", path: "tasks/compare" }, { label: "质量门禁", path: "tasks/gate" }, { label: "待审批", path: "tasks/approvals" }] },
    { key: "quality", label: "质量工作台", tabs: [
      { label: "业务闭环", path: "quality/business" },
      { label: "仓库测试", path: "quality/repository" },
      { label: "独立能力", path: "quality/capabilities" },
      { label: "闭环运行", path: "quality/runtime" },
      { label: "固定评测", path: "quality/evaluations" },
      { label: "模型评测", path: "quality/model-evaluations" },
      { label: "规则工作台", path: "quality" },
      { label: "证据库", path: "quality/evidence" },
      { label: "任务与审批", path: "quality/runs" },
      { label: "Skills 目录", path: "quality/skills" },
    ] },
  ],
  admin: [
    { key: "models", label: "全局模型配置", tabs: [{ label: "模型供应商", path: "models/providers" }, { label: "模型路由规则", path: "models/routing" }, { label: "连接测试", path: "models/test" }] },
    { key: "system", label: "系统管理", tabs: [{ label: "用户管理", path: "system/users" }, { label: "环境检测", path: "system/health" }, { label: "通知配置", path: "system/notifications" }, { label: "用量统计", path: "system/usage" }] },
    { key: "audit", label: "平台审计", tabs: [{ label: "审计日志", path: "audit/logs" }] },
  ],
};

export function layerOf(pathname: string): Layer {
  if (pathname.startsWith("/admin")) return "admin";
  if (pathname.startsWith("/project/")) return "project";
  return "global";
}

export function projectIdOf(pathname: string): string | undefined {
  return pathname.match(/^\/project\/([^/]+)/)?.[1];
}

function patternMatch(pathname: string, pattern: string): boolean {
  const re = new RegExp(`^/${pattern.replace(/:[^/]+/g, "[^/]+")}/?$`);
  return re.test(pathname);
}

export function basePath(layer: Layer, pid?: string): string {
  if (layer === "project") return `/project/${pid ?? ""}`;
  if (layer === "admin") return "/admin";
  return "";
}

export function tabHref(layer: Layer, pid: string | undefined, path: string): string {
  const p = path.replace(":rid", DEFAULT_REQUIREMENT_ID);
  return `${basePath(layer, pid)}/${p}`.replace(/\/+/g, "/");
}

export interface ResolvedNav {
  layer: Layer;
  pid?: string;
  relative: string;
  menu?: MenuItem;
  tab?: MenuTab;
}

export function resolveNav(pathname: string): ResolvedNav {
  const layer = layerOf(pathname);
  let relative = pathname;
  let pid: string | undefined;
  if (layer === "project") {
    pid = projectIdOf(pathname);
    relative = pathname.replace(/^\/project\/[^/]+/, "") || "/";
  } else if (layer === "admin") {
    relative = pathname.replace(/^\/admin/, "") || "/";
  }
  for (const menu of MENUS[layer]) {
    for (const tab of menu.tabs) {
      if (patternMatch(relative, tab.path)) return { layer, pid, relative, menu, tab };
    }
  }
  return { layer, pid, relative };
}
