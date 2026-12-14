import { useCallback, useEffect, useState } from "react";
import { tasksApi } from "@/api";
import type { Task } from "@/api/types";

const POLL_INTERVAL_MS = 2000;

/**
 * 轮询后端真实任务记录（地基一 W1：替代原 localStorage + advanceTasks 模拟）。
 * 页面隐藏时暂停轮询，回到前台立即补一次。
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
      /* 网络波动时保留旧数据，下一轮再试 */
    }
  }, [projectId]);

  useEffect(() => {
    void reload();
    const timer = setInterval(() => {
      if (document.visibilityState === "visible") void reload();
    }, POLL_INTERVAL_MS);
    return () => clearInterval(timer);
  }, [reload]);

  return { tasks, reload };
}
