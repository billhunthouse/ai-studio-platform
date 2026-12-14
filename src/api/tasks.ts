import { del, get, post, projectHttp } from "./http";
import type { Task, VersionSnapshot } from "./types";

export const tasksApi = {
  /** 运行时任务（真实记录，新→旧） */
  list: (projectId: string) => projectHttp(projectId).get<Task[]>("/tasks"),
  /** 历史演示数据（taskHistory 种子，只读，将逐步退役） */
  history: () => get<Task[]>("/tasks/history"),
  get: (id: string) => get<Task>(`/tasks/${encodeURIComponent(id)}`),
  create: (name: string, type: string, link?: string) => post<Task>("/tasks", { name, type, link }),
  finish: (id: string, ok: boolean, result?: string) =>
    post<Task>(`/tasks/${encodeURIComponent(id)}/finish`, { ok, result }),
  cancel: (id: string) => post<Task>(`/tasks/${encodeURIComponent(id)}/cancel`),
  retry: (id: string) => post<Task>(`/tasks/${encodeURIComponent(id)}/retry`),
  remove: (id: string) => del<null>(`/tasks/${encodeURIComponent(id)}`),
  clearCompleted: () => post<{ removed: number }>("/tasks/clear-completed"),
  /** 轮询任务直到终态（服务端后台任务派发后等待结果用） */
  waitDone: async (id: string, intervalMs = 1500): Promise<Task> => {
    for (;;) {
      const task = await get<Task>(`/tasks/${encodeURIComponent(id)}`);
      if (task.status !== "进行中") return task;
      await new Promise((resolve) => setTimeout(resolve, intervalMs));
    }
  },
  versions: (kind?: string) => get<VersionSnapshot[]>(`/versions${kind ? `?kind=${encodeURIComponent(kind)}` : ""}`),
  compare: (aId: string, bId: string) =>
    get<{ left: VersionSnapshot; right: VersionSnapshot }>(
      `/versions/compare?a=${encodeURIComponent(aId)}&b=${encodeURIComponent(bId)}`,
    ),
};
