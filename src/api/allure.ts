import { download, projectHttp } from "./http";

export interface AllureReportStatus {
  status: "ready" | "not_generated";
  version: string;
  finalStatus?: string;
  allureStatus?: string;
  rawPytestAvailable?: boolean;
  generatedAt?: string;
  sha256?: string;
}

export function allureApi(pid: string) {
  const http = projectHttp(pid);
  const path = (runId: string) => `/runtime/runs/${encodeURIComponent(runId)}/allure`;
  return {
    status: (runId: string) => http.get<AllureReportStatus>(path(runId)),
    generate: (runId: string) => http.post<AllureReportStatus>(path(runId)),
    report: (runId: string) => download(`${path(runId)}/report`, pid),
  };
}
