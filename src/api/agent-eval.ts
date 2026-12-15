import { projectHttp } from "./http";
import type { AgentChatInput, AgentChatResult, AgentEvalDataset, AgentEvalRun, AgentHealth, AgentTarget, AgentTargetInput, AgentReviewInput, AgentReviewState } from "./types";

export function agentEvalApi(pid: string) {
  const http = projectHttp(pid);
  return {
    targets: () => http.get<{ items: AgentTarget[] }>("/agent-eval/targets"),
    saveTarget: (body: AgentTargetInput) => http.post<AgentTarget>("/agent-eval/targets", body),
    health: (targetId: string) => http.get<{ targetId: string; targetRevision: number; health: AgentHealth }>(`/agent-eval/health?targetId=${encodeURIComponent(targetId)}`),
    datasets: () => http.get<{ items: AgentEvalDataset[] }>("/agent-eval/datasets"),
    evaluate: (body: { targetId: string; datasetId: string; idempotencyKey: string; repetitions: number; concurrency: number; sourceRunId?: string }) => http.post<AgentEvalRun>("/agent-eval/evaluations", body),
    runs: () => http.get<AgentEvalRun[]>("/agent-eval/runs"),
    run: (id: string) => http.get<AgentEvalRun>(`/agent-eval/runs/${encodeURIComponent(id)}`),
    review: (id: string, body: AgentReviewInput) => http.post<AgentReviewState>(`/agent-eval/runs/${encodeURIComponent(id)}/reviews`, body),
    chat: (input: AgentChatInput) => http.post<AgentChatResult>("/agent-eval/chat", input),
  };
}
