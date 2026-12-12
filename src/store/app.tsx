import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { projectsApi, tasksApi } from "@/api";
import type { Project, RoleName } from "@/api/types";
import { setActiveProjectId } from "@/api/http";
import { useTaskPolling } from "@/hooks/useTaskPolling";
import { setErrorNotifier } from "@/lib/notify";
import { useAuth } from "./auth";

export interface ToastItem {
  id: number;
  message: string;
}

interface AppStore {
  projects: Project[];
  projectsReady: boolean;
  projectId: string;
  projectName: string;
  projectRole: RoleName | "";
  isAdmin: boolean;
  setProjectId: (id: string) => void;
  refreshProjects: () => Promise<Project[]>;
  /** 登记一个真实后台任务；传入 action 时跟踪其成败并回写任务记录，action 的异常会原样抛出 */
  addTask: <T>(name: string, type?: string, action?: () => Promise<T>) => Promise<T | undefined>;
  pauseTask: (id: string) => void;
  retryTask: (id: string) => void;
  removeTask: (id: string) => void;
  clearCompleted: () => void;
  dockOpen: boolean;
  setDockOpen: (open: boolean) => void;
  toasts: ToastItem[];
  toast: (message: string) => void;
}

const AppCtx = createContext<AppStore | null>(null);
const TaskCtx = createContext<ReturnType<typeof useTaskPolling>["tasks"] | null>(null);

function initialProject(): string {
  try {
    return localStorage.getItem("ast.project") || "";
  } catch {
    return "";
  }
}

export function AppProvider({ children }: { children: ReactNode }) {
  const { user, isAdmin } = useAuth();
  const [projects, setProjects] = useState<Project[]>([]);
  const [projectsReady, setProjectsReady] = useState(false);
  const [projectId, setProjectIdState] = useState(initialProject);
  const [dockOpen, setDockOpen] = useState(false);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const { tasks, reload: reloadTasks } = useTaskPolling(projectId);

  const toast = useCallback((message: string) => {
    const id = Date.now() + Math.random();
    setToasts((list) => [...list, { id, message }]);
    window.setTimeout(() => setToasts((list) => list.filter((t) => t.id !== id)), 2600);
  }, []);

  const applyProject = useCallback((id: string) => {
    setProjectIdState(id);
    setActiveProjectId(id || null);
    try {
      if (id) localStorage.setItem("ast.project", id);
    } catch {
      /* ignore */
    }
  }, []);

  const refreshProjects = useCallback(async () => {
    if (!user) {
      setProjects([]);
      setProjectsReady(true);
      return [];
    }
    setProjectsReady(false);
    try {
      const list = await projectsApi.list();
      setProjects(list);
      setProjectIdState((current) => {
        const next = list.some((item) => item.id === current) ? current : list[0]?.id ?? "";
        setActiveProjectId(next || null);
        try {
          if (next) localStorage.setItem("ast.project", next);
        } catch {
          /* ignore */
        }
        return next;
      });
      return list;
    } finally {
      setProjectsReady(true);
    }
  }, [user]);

  useEffect(() => {
    void refreshProjects();
  }, [refreshProjects]);

  useEffect(() => {
    setActiveProjectId(projectId || null);
  }, [projectId]);

  useEffect(() => {
    setErrorNotifier(toast);
    return () => setErrorNotifier(null);
  }, [toast]);

  const setProjectId = useCallback((id: string) => {
    applyProject(id);
  }, [applyProject]);

  /** 登记真实任务记录；传入 action 时跟踪其成败并回写（异常原样抛出，由调用方处理） */
  const addTask = useCallback(
    async <T,>(name: string, type = "生成", action?: () => Promise<T>): Promise<T | undefined> => {
      setDockOpen(true);
      const record = await tasksApi.create(name, type);
      void reloadTasks();
      if (!action) return undefined;
      try {
        const result = await action();
        await tasksApi.finish(record.id, true);
        void reloadTasks();
        return result;
      } catch (err) {
        await tasksApi
          .finish(record.id, false, err instanceof Error ? err.message : "执行失败")
          .catch(() => undefined);
        void reloadTasks();
        throw err;
      }
    },
    [reloadTasks],
  );

  const pauseTask = useCallback(
    (id: string) => {
      tasksApi
        .cancel(id)
        .then((task) => {
          void reloadTasks();
          toast(task.result ?? "已提交停止请求");
        })
        .catch((err) => toast(err instanceof Error ? err.message : "暂停失败"));
    },
    [reloadTasks, toast],
  );

  const retryTask = useCallback(
    (id: string) => {
      tasksApi
        .retry(id)
        .then(() => void reloadTasks())
        .catch((err) => toast(err instanceof Error ? err.message : "重试失败"));
    },
    [reloadTasks, toast],
  );

  const removeTask = useCallback(
    (id: string) => {
      tasksApi
        .remove(id)
        .then(() => void reloadTasks())
        .catch((err) => toast(err instanceof Error ? err.message : "移除失败"));
    },
    [reloadTasks, toast],
  );

  const clearCompleted = useCallback(() => {
    tasksApi
      .clearCompleted()
      .then(() => void reloadTasks())
      .catch((err) => toast(err instanceof Error ? err.message : "清理失败"));
  }, [reloadTasks, toast]);

  const project = projects.find((item) => item.id === projectId);
  const projectRole = useMemo<RoleName | "">(() => {
    if (!project || !user) return "";
    if (isAdmin) return "管理员";
    return project.members.find((member) => member.userId === user.id)?.role ?? "";
  }, [project, user, isAdmin]);

  const value = useMemo<AppStore>(() => ({
    projects,
    projectsReady,
    projectId,
    projectName: project?.name ?? "",
    projectRole,
    isAdmin,
    setProjectId,
    refreshProjects,
    addTask,
    pauseTask,
    retryTask,
    removeTask,
    clearCompleted,
    dockOpen,
    setDockOpen,
    toasts,
    toast,
  }), [projects, projectsReady, projectId, project, projectRole, isAdmin, setProjectId, refreshProjects, addTask, pauseTask, retryTask, removeTask, clearCompleted, dockOpen, toasts, toast]);

  if (user && !projectsReady) {
    return <div className="h-screen grid place-items-center bg-ink-100 text-xs text-ink-500">正在加载项目…</div>;
  }

  return (
    <AppCtx.Provider value={value}>
      <TaskCtx.Provider value={tasks}>{children}</TaskCtx.Provider>
    </AppCtx.Provider>
  );
}

export function useApp(): AppStore {
  const ctx = useContext(AppCtx);
  if (!ctx) throw new Error("useApp 必须在 AppProvider 内使用");
  return ctx;
}

export function useTasks() {
  const ctx = useContext(TaskCtx);
  if (!ctx) throw new Error("useTasks 必须在 AppProvider 内使用");
  return ctx;
}
