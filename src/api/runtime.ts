import { projectHttp, download } from "./http";
import type { CapabilityRequest, CapabilityRun, RuntimeEnvironment, RuntimeRun, RuntimeCorrection, EvaluationDataset, RetrievalEvaluationRun, ModelEvaluationDataset, ModelEvaluationRun } from "./types";
export function runtimeApi(pid: string) {
  const http = projectHttp(pid);
  const path = (id: string) => "/runtime/runs/" + encodeURIComponent(id);
  return {
    capabilityRuns: () => http.get<CapabilityRun[]>("/runtime/capabilities"),
    capabilityRun: (id: string) => http.get<CapabilityRun>(path(id)),
    submitCapability: (request: CapabilityRequest) => http.post<CapabilityRun>("/runtime/capabilities", request),
    reviewCapability: (id: string, artifactSha256: string, decision: "approved" | "rejected", note: string) => http.post<CapabilityRun>("/runtime/capabilities/" + encodeURIComponent(id) + "/review", { artifactSha256, decision, note }),
    modelDataset: () => http.get<ModelEvaluationDataset>("/runtime/model-evaluation-dataset"),
    evaluateModel: (datasetId: string, idempotencyKey: string) => http.post<ModelEvaluationRun>("/runtime/model-evaluations", { datasetId, idempotencyKey }),
    modelEvaluation: (id: string) => http.get<ModelEvaluationRun>(path(id)),
    datasets: () => http.get<EvaluationDataset[]>("/runtime/evaluation-datasets"),
    prepareDataset: (datasetId: string, idempotencyKey: string) => http.post<{ kbId: string; indexTaskId: string }>("/runtime/evaluation-datasets/prepare", { datasetId, idempotencyKey }),
    evaluate: (datasetId: string, kbId: string, idempotencyKey: string) => http.post<RetrievalEvaluationRun>("/runtime/evaluations", { datasetId, kbId, idempotencyKey }),
    evaluation: (id: string) => http.get<RetrievalEvaluationRun>(path(id)),
    environments: () => http.get<RuntimeEnvironment[]>("/runtime/environments"),
    environment: (data: { name: string; apiUrl: string; webUrl: string }) => http.post<RuntimeEnvironment>("/runtime/environments", data),
    runs: () => http.get<RuntimeRun[]>("/runtime/runs"),
    run: (id: string) => http.get<RuntimeRun>(path(id)),
    submit: (request: Record<string, unknown>, idempotencyKey: string) => http.post<RuntimeRun>("/runtime/runs", { request, idempotencyKey }),
    review: (id: string, decision: "approved" | "rejected", note: string, manifestSha256: string) => http.post<RuntimeRun>(path(id) + "/review", { decision, note, manifestSha256 }),
    cancel: (id: string) => http.post<RuntimeRun>(path(id) + "/cancel"),
    retry: (id: string) => http.post<RuntimeRun>(path(id) + "/retry"),
    corrections: (id: string) => http.get<RuntimeCorrection[]>(path(id) + "/corrections"),
    proposeCorrection: (id: string, body: { rationale: string; basis: string; apiCases: unknown[] }) => http.post<RuntimeCorrection>(path(id) + "/corrections", body),
    reviewCorrection: (id: string, proposalSha256: string, decision: "approved" | "rejected", note: string) => http.post<RuntimeCorrection>("/runtime/corrections/" + encodeURIComponent(id) + "/review", { proposalSha256, decision, note }),
    executeCorrection: (id: string) => http.post<RuntimeRun>("/runtime/corrections/" + encodeURIComponent(id) + "/execute"),
    trajectoryAudit: (id: string) => http.post(path(id) + "/trajectory-audit"),
    qualityReport: (id: string) => http.post(path(id) + "/quality-report"),
    baseline: (id: string, note: string) => http.post(path(id) + "/visual-baseline", { decision: "approved", note }),
    download: (id: string) => download("/runtime/artifacts/" + encodeURIComponent(id) + "/download", pid),
  };
}
