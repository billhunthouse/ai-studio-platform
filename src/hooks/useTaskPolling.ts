import { useCallback, useEffect, useState } from "react";
import { tasksApi } from "@/api";
import type { Task } from "@/api/types";

export const ACTIVE_TASK_POLL_MS = 2000;

function hasActiveTask(tasks: Task[]) {
  return tasks.some((task) => task.status === "进行中");
}

/**
 * 轮询后端真实任务记录（地基一 W1：替代原 localStorage + advanceTasks 模拟）。
 * 仅在存在“进行中”任务时每 2 秒轮询；无活跃任务完全停止定时器。
 * 新任务创建、取消、重试等操作会触发 ast:tasks-changed 事件立即刷新；
 * 页面重新可见或获得焦点时补一次当前快照。
 */
export function useTaskPolling(projectId: string) {
  const [tasks, setTasks] = useState<Task[]>([]);

  const reload = useCallback(async () => {
    if (!projectId) {
      setTasks([]);
      return;
    }
    try {
      setTasks(await tasksApi.list(projectId));
    } catch {
      // 网络波动时保留旧数据；若仍有进行中任务，复制一次引用以重新调度下一轮重试
      setTasks((prev) => [...prev]);
    }
  }, [projectId]);

  useEffect(() => {
    void reload();
    const refreshOnVisible = () => {
      if (document.visibilityState === "visible") void reload();
    };
    const refreshOnFocus = () => void reload();
    window.addEventListener("focus", refreshOnFocus);
    window.addEventListener("ast:tasks-changed", refreshOnFocus);
    document.addEventListener("visibilitychange", refreshOnVisible);
    return () => {
      window.removeEventListener("focus", refreshOnFocus);
      window.removeEventListener("ast:tasks-changed", refreshOnFocus);
      document.removeEventListener("visibilitychange", refreshOnVisible);
    };
  }, [reload]);

  useEffect(() => {
    if (!projectId || document.visibilityState !== "visible" || !hasActiveTask(tasks)) return;
    const timer = window.setTimeout(() => {
      void reload();
    }, ACTIVE_TASK_POLL_MS);
    return () => window.clearTimeout(timer);
  }, [projectId, tasks, reload]);

  return { tasks, reload };
}
