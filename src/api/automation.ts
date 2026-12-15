import { projectHttp } from "./http";
import type { AutomationAssetPackage, AutomationCaseSource, AutomationOracleRecord, AutomationPreparationPreview, AutomationPreparationRequest, RuntimeRun } from "./types";

export interface AutomationUsage {
  calls?: number | null;
  inputTokens?: number | null;
  outputTokens?: number | null;
}

export interface AutomationPrepared {
  id: string;
  projectId: string;
  caseId: string;
  packageId: string;
  irHash: string;
  scriptHash: string;
  ir?: {
    case_version?: string;
    source_commit?: string;
    asset_references?: { asset_id: string; version: string }[];
    oracle_references?: string[];
    [key: string]: unknown;
  };
  oracles?: {
    id: string;
    source_type: string;
    source_id: string;
    source_version: string;
    source_hash: string;
    [key: string]: unknown;
  }[];
  usage?: AutomationUsage | null;
}

export interface AutomationAssertion {
  id: string;
  status?: string;
  required?: boolean;
  oracleId?: string;
  expected?: unknown;
  actual?: unknown;
  source?: { file?: string; sha256?: string | null };
  error?: string;
}

export type AutomationRun = Omit<RuntimeRun, "output"> & {
  output: RuntimeRun["output"] & {
    finalStatus?: string;
    assertionResults?: AutomationAssertion[];
    integrityIssues?: string[];
    executionIssues?: string[];
    usage?: AutomationUsage | null;
    assetHashes?: Record<string, string>;
    irHash?: string;
    oracleHash?: string;
    scriptHash?: string;
    sourceCommit?: string;
  };
};

export function automationApi(pid: string) {
  const http = projectHttp(pid);
  return {
    cases: () => http.get<AutomationCaseSource[]>("/testcases"),
    packages: () => http.get<AutomationAssetPackage[]>("/automation/packages"),
    oracles: () => http.get<AutomationOracleRecord[]>("/automation/oracles"),
    preview: (input: AutomationPreparationRequest) => http.post<AutomationPreparationPreview>("/automation/preview", input),
    prepare: (input: AutomationPreparationRequest) => http.post<AutomationPrepared>("/automation/prepare", input),
    script: (id: string) => http.get<{ source: string; sha256: string; caseId: string }>(`/automation/prepared/${encodeURIComponent(id)}/script`),
    prepared: () => http.get<AutomationPrepared[]>("/automation/prepared"),
    runs: () => http.get<AutomationRun[]>("/automation/runs"),
    submit: (preparedId: string, environmentId: string, idempotencyKey: string) =>
      http.post<AutomationRun>("/automation/runs", { preparedId, environmentId, idempotencyKey }),
  };
}
