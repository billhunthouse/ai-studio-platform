import { get, post } from "./http";
import type { Task } from "./types";

/** 流水线节点 key */
export type PipelineNodeKey = "clone" | "detect" | "mine" | "cases" | "review";

export type PipelineNodeStatus = "pending" | "running" | "ok" | "skipped" | "failed";

export interface PipelineNode {
  key: PipelineNodeKey;
  name: string;
  status: PipelineNodeStatus;
  error: string;
  result: Record<string, unknown>;
}

export interface Pipeline {
  id: string;
  projectId: string;
  repoUrl: string;
  repoName: string;
  branch: string;
  role: string;
  system: string;
  actor: string;
  nodes: Record<PipelineNodeKey, PipelineNode>;
  status: "pending" | "running" | "completed" | "failed";
  createdAt: string;
  finishedAt: string;
  error: string;
}

export const pipelineApi = {
  /** 创建并启动一条导入流水线（后台任务，进度走全局任务悬浮窗） */
  create: (input: {
    repoUrl: string;
    repoName: string;
    branch?: string;
    role?: string;
    system?: string;
    enabled?: PipelineNodeKey[];
  }) => post<{ pipeline: Pipeline; task: Task }>("/pipelines", input),
  list: () => get<Pipeline[]>("/pipelines"),
  get: (id: string) => get<Pipeline>(`/pipelines/${encodeURIComponent(id)}`),
  resume: (id: string, resumeFrom?: PipelineNodeKey) =>
    post<{ pipeline: Pipeline; task: Task; resumeFrom: string }>(
      `/pipelines/${encodeURIComponent(id)}/resume`,
      { resumeFrom: resumeFrom ?? null },
    ),
  skip: (id: string, node: PipelineNodeKey) =>
    post<Pipeline>(`/pipelines/${encodeURIComponent(id)}/skip`, { node }),
};
