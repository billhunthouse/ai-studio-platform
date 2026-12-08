import { Link } from "react-router-dom";
import type { ToolCall } from "@/api/types";
import { Icon } from "@/components/ui";

/** 产物类型 → 处理出口（宁可漏不可错：仅工具名明确指向某模块时展示） */
const EXIT_RULES: { match: RegExp; label: string; path: (pid: string) => string }[] = [
  { match: /defect/i, label: "去处理：缺陷管理", path: (pid) => `/project/${pid}/tasks/defects` },
  { match: /orchestrate|generate|case/i, label: "去处理：用例评审", path: (pid) => `/project/${pid}/testcases/review` },
  { match: /api|endpoint/i, label: "去处理：接口管理", path: (pid) => `/project/${pid}/api` },
  { match: /trace|symbol|source|security/i, label: "去处理：追溯中心", path: (pid) => `/project/${pid}/trace` },
];

/** AI 产出沉淀引导：按助手消息的工具调用记录给出对应模块的「去处理」出口 */
export function ChatArtifactLinks({ toolCalls, projectId }: { toolCalls?: ToolCall[]; projectId: string }) {
  if (!toolCalls?.length) return null;
  const seen = new Set<string>();
  const links = toolCalls.flatMap((t) => {
    const rule = EXIT_RULES.find((r) => r.match.test(t.name));
    if (!rule || seen.has(rule.label)) return [];
    seen.add(rule.label);
    return [rule];
  });
  if (!links.length) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 border-t border-line/70 pt-2">
      <span className="text-[10px] text-ink-500">产出沉淀：</span>
      {links.map((r) => (
        <Link
          key={r.label}
          to={r.path(projectId)}
          className="inline-flex items-center gap-1 rounded-full border border-brand-200 bg-brand-50 px-2 py-0.5 text-[11px] font-medium text-brand-600 hover:bg-brand-100"
        >
          {r.label}
          <Icon name="chevron-right" size={11} />
        </Link>
      ))}
    </div>
  );
}
