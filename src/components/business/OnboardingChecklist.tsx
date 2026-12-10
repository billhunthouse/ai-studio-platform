import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Project } from "@/api/types";
import { useApp, useTasks } from "@/store/app";
import { useAuth } from "@/store/auth";
import { Card, Icon } from "@/components/ui";

/** 新手清单项 */
interface CheckItem {
  key: string;
  label: string;
  done: boolean;
  /** 跳转路径或点击动作 */
  to?: string;
  onClick?: () => void;
}

/**
 * 新手清单（批次 1）：五项上手任务，完成状态按真实数据自动判定。
 * 「不再显示」偏好：暂无后端用户偏好接口，先用 localStorage 按用户 id 隔离（后续可迁移到偏好接口）。
 */
export function OnboardingChecklist({ projects, onCreateProject }: { projects: Project[]; onCreateProject: () => void }) {
  const { projectId } = useApp();
  const { user } = useAuth();
  const tasks = useTasks();
  const navigate = useNavigate();
  const storageKey = `onboarding-dismissed:${user?.id ?? "anon"}`;
  const [dismissed, setDismissed] = useState(() => {
    try { return localStorage.getItem(storageKey) === "1"; } catch { return false; }
  });
  const [expanded, setExpanded] = useState(false);

  const project = useMemo(() => projects.find((p) => p.id === projectId) ?? projects[0], [projects, projectId]);
  const pid = project?.id;

  const items: CheckItem[] = useMemo(() => {
    const hasExecuted = tasks.length > 0;
    const hasFinished = tasks.some((t) => t.status === "已完成");
    return [
      { key: "project", label: "创建或加入一个项目", done: projects.length > 0, onClick: onCreateProject },
      { key: "requirement", label: "创建一条需求", done: (project?.requirementCount ?? 0) > 0, to: pid ? `/project/${pid}/requirements` : undefined },
      { key: "cases", label: "生成一批测试用例", done: (project?.caseCount ?? 0) > 0, to: pid ? `/project/${pid}/testcases/generate` : undefined },
      { key: "run", label: "完成一次执行", done: hasExecuted, to: pid ? `/project/${pid}/api/suites` : undefined },
      { key: "report", label: "查看一次任务报告", done: hasFinished, to: pid ? `/project/${pid}/tasks` : undefined },
    ];
  }, [projects, project, pid, tasks, onCreateProject]);

  if (dismissed) return null;
  const doneCount = items.filter((i) => i.done).length;
  const allDone = doneCount === items.length;

  if (allDone && !expanded) {
    return (
      <Card>
        <button type="button" onClick={() => setExpanded(true)}
          className="flex w-full items-center gap-2 text-left text-[12px] text-ink-500 hover:text-ink-700">
          <Icon name="check" size={14} className="text-emerald-600" />
          新手清单已全部完成（{doneCount} / {items.length}），点击展开查看
        </button>
      </Card>
    );
  }

  return (
    <Card
      title="新手清单"
      extra={
        <div className="flex items-center gap-3">
          <span className="text-[11px] text-ink-500">已完成 {doneCount} / {items.length}</span>
          {allDone && (
            <button type="button" onClick={() => setExpanded(false)} className="text-[11px] text-ink-400 hover:text-ink-600">收起</button>
          )}
          <button
            type="button"
            onClick={() => {
              setDismissed(true);
              try { localStorage.setItem(storageKey, "1"); } catch { /* 隐私模式下忽略 */ }
            }}
            className="text-[11px] text-ink-400 hover:text-ink-600"
          >
            不再显示
          </button>
        </div>
      }
    >
      <div className="space-y-1">
        {items.map((item) => (
          <button
            key={item.key}
            type="button"
            disabled={item.done || (!item.to && !item.onClick)}
            onClick={() => { if (item.onClick) item.onClick(); else if (item.to) navigate(item.to); }}
            className="group flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left transition-colors enabled:hover:bg-ink-50 disabled:cursor-default"
          >
            <span className={
              "grid h-5 w-5 shrink-0 place-items-center rounded-full border " +
              (item.done ? "border-emerald-500 bg-emerald-500 text-white" : "border-ink-300 text-transparent group-enabled:border-brand-400")
            }>
              <Icon name="check" size={12} />
            </span>
            <span className={"flex-1 text-[12.5px] " + (item.done ? "text-ink-400 line-through" : "text-ink-800")}>{item.label}</span>
            {!item.done && <Icon name="chevron-right" size={14} className="text-ink-300 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-500" />}
          </button>
        ))}
      </div>
    </Card>
  );
}
