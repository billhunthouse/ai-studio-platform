import { post } from "./http";

export interface PocAssertionResult {
  type: string;
  expression: string;
  expected: string;
  actual: string;
  pass: boolean;
}

export interface PocResult {
  requirement: { id: string; title: string; status: string };
  api: { id: string; method: string; path: string; service: string };
  relation: { id: string; type: string; status: string };
  case: {
    id: string; title: string; status: string; requirementId: string;
    relatedApi: string; assertions: Array<{ type: string; expression: string; expected: string }>;
    scriptSha256: string;
  };
  script: { sha256: string; syntaxOk: boolean; error: string; lines: number; content: string };
  run: {
    verdict: string; detail: string; http: number | null; elapsedMs: number | null;
    assertions: PocAssertionResult[]; traceId: string;
  };
  reportId: string;
  environment: { baseUrl: string };
}

export const pocApi = {
  run: (body: {
    requirementTitle: string;
    requirementDescription?: string;
    priority?: "P0" | "P1" | "P2";
    method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
    path: string;
    requestQuery?: string;
    requestBody?: Record<string, unknown> | null;
    assertions?: Array<{ type: string; expression: string; expected: string }>;
  }) => post<PocResult>("/poc/minimal", body),
};
