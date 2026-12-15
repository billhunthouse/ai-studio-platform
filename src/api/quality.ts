import { get, projectHttp } from "./http";
import type {
  QualityCatalog, QualityEvidence, QualityEvidenceKind, QualityReview, QualityRun, QualitySource, QualityWorkspace,
} from "./types";

export interface QualityGate {
  projectId: string;
  passRate: number | null;
  passed: number;
  total: number;
  lastExecutedAt: string | null;
  openDefects: number;
  openP0P1: number;
  disclaimer: string;
}

export interface CommerceDemo {
  mode: "local-synthetic";
  realPayment: false;
  score: {
    score: number; grade: string; verdict: string; label: string; formula: string;
    dimensions: { name: string; weight: number; score: number; deferredRules: string[] }[];
    calibration: { weightsTotal: number; evaluatedWeights: number; method: string;
      checks: { name: string; passed: boolean }[] };
  };
  cases: { id: string; type: string; kind: "功能" | "流程" | "API" | "分析"; source: string; method: string; expected: string; execution: string }[];
  execution: { passed: boolean; summary: string; injectedFault: string;
    order: { id: string; amount: string; status: string; ledger_entries: number };
    checks: { id: string; passed: boolean; error?: string }[] };
  draft: { id: string; title: string; status: string };
  analysis: { classification: { candidates: string[] }; rootCause: string; nextEvidence: string };
  codeImpact: { status: "not_run"; entry: string; note: string };
  runIds: string[];
  note: string;
}

export function qualityApi(projectId: string) {
  const http = projectHttp(projectId);
  return {
    workspace: () => http.get<QualityWorkspace>("/quality/workspace"),
    catalog: () => http.get<QualityCatalog>("/quality/catalog"),
    commerceDemo: () => http.post<CommerceDemo>("/quality/commerce-demo"),
    target: (appUrl: string) => http.put("/quality/target", { appUrl }),
    sources: () => http.get<QualitySource[]>("/quality/sources"),
    snapshot: (id: string, kind: "requirement" | "design" | "api") =>
      http.post<QualityEvidence>("/quality/sources/" + encodeURIComponent(id) + "?kind=" + kind),
    addEvidence: (input: { kind: QualityEvidenceKind; title: string; body: string }) =>
      http.post<QualityEvidence>("/quality/evidence", input),
    evidence: (id: string) => http.get<QualityEvidence>("/quality/evidence/" + encodeURIComponent(id)),
    junit: (id: string) => http.get<Record<string, unknown>>("/quality/evidence/" + encodeURIComponent(id) + "/junit"),
    run: (id: string) => http.get<QualityRun>("/quality/runs/" + encodeURIComponent(id)),
    execute: (input: { skill: string; input: Record<string, unknown>; evidenceIds: string[]; upstreamIds: string[]; useModel: boolean }) =>
      http.post<QualityRun>("/quality/runs", input),
    review: (id: string, decision: Exclude<QualityReview, "pending">, note: string) =>
      http.post<QualityRun>("/quality/runs/" + encodeURIComponent(id) + "/review", { decision, note }),
  };
}

qualityApi.gate = () => get<QualityGate>("/quality-gate");
