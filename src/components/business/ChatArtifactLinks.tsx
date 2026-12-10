import { Link } from "react-router-dom";
import type { ToolCall } from "@/api/types";
import { Icon } from "@/components/ui";

/**
 * 产物类型 → 处理出口（宁可漏不可错：仅工具明确产生可落库产物时展示；
 * 只读分析类工具——search_trace/search_symbol/explain_method 等——不产生出口）。
 * 出口携带对话上下文过滤参数（?q=），目标页读取后初始化筛选，只展示对话涉及的内容。
 */
interface ExitRule {
  match: RegExp;
  label: string;
  path: (pid: string, q?: string) => string;
  /** 从工具参数中提取过滤关键词 */
  query?: (args: string) => string | undefined;
}

function argsKeyword(args: string, keys: string[]): string | undefined {
  try {
    const obj = JSON.parse(args) as Record<string, unknown>;
    for (const k of keys) {
      const v = obj[k];
      if (typeof v === "string" && v.trim()) return v.trim().slice(0, 40);
    }
  } catch { /* 参数非 JSON 时放弃过滤，退化为模块首页 */ }
  return undefined;
}

const EXIT_RULES: ExitRule[] = [
  {
    // 缺陷草稿/流转：真实产物 → 缺陷管理，按标题关键词过滤
    match: /^(create_defect_draft|transition_defect|add_defect_comment)$/,
    label: "去处理：缺陷管理",
    path: (pid, q) => `/project/${pid}/tasks/defects${q ? `?q=${encodeURIComponent(q)}` : ""}`,
    query: (args) => argsKeyword(args, ["title"]),
  },
  {
    // 主控编排：产出为编排计划与后续任务 → 任务与报告
    match: /^orchestrate_agents$/,
    label: "去处理：任务与报告",
    path: (pid) => `/project/${pid}/tasks`,
  },
  {
    // 接口查询且对话涉及接口定义调整时 → 接口管理按关键词过滤
    match: /^find_api$/,
    label: "去处理：接口管理",
    path: (pid, q) => `/project/${pid}/api${q ? `?q=${encodeURIComponent(q)}` : ""}`,
    query: (args) => argsKeyword(args, ["keyword"]),
  },
];

/** AI 产出沉淀引导：按助手消息的工具调用记录给出对应模块的「去处理」出口（带上下文过滤） */
export function ChatArtifactLinks({ toolCalls, projectId }: { toolCalls?: ToolCall[]; projectId: string }) {
  if (!toolCalls?.length) return null;
  const seen = new Set<string>();
  const links = toolCalls.flatMap((t) => {
    const rule = EXIT_RULES.find((r) => r.match.test(t.name));
    if (!rule || seen.has(rule.label)) return [];
    seen.add(rule.label);
    return [{ rule, q: rule.query?.(t.args) }];
  });
  if (!links.length) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-line/70 pt-2">
      <span className="text-[10px] text-ink-500">产出沉淀：</span>
      {links.map(({ rule, q }) => (
        <Link
          key={rule.label}
          to={rule.path(projectId, q)}
          title={q ? `按对话涉及内容过滤：${q}` : undefined}
          className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-600 hover:bg-brand-100"
        >
          {rule.label}
          <Icon name="chevron-right" size={11} />
        </Link>
      ))}
    </div>
  );
}
