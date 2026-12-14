import { get, post } from "./http";
import type {
  ApiVersionDiffResponse, ApiVersionImpactResponse, ApiVersionListResponse, ApiVersionRecord,
} from "./types";

const enc = encodeURIComponent;

export const apiVersionsApi = {
  list: (filters?: { service?: string; catalog?: string; keyword?: string }) => {
    const qs = new URLSearchParams();
    if (filters?.service) qs.set("service", filters.service);
    if (filters?.catalog) qs.set("catalog", filters.catalog);
    if (filters?.keyword) qs.set("keyword", filters.keyword);
    const query = qs.toString();
    return get<ApiVersionListResponse>(`/api-versions${query ? `?${query}` : ""}`);
  },
  byApi: (apiId: string) => get<{
    api: { id: string; method: string; path: string; summary: string; service: string; catalogPath: string; status: string };
    versions: ApiVersionRecord[];
    currentVersion: number;
  }>(`/api-defs/${enc(apiId)}/versions`),
  detail: (versionId: string) => get<ApiVersionRecord>(`/api-versions/${enc(versionId)}`),
  diff: (apiId: string, fromVersionId = "", toVersionId = "") => {
    const qs = new URLSearchParams();
    if (fromVersionId) qs.set("fromVersionId", fromVersionId);
    if (toVersionId) qs.set("toVersionId", toVersionId);
    return get<ApiVersionDiffResponse>(`/api-defs/${enc(apiId)}/versions/diff?${qs.toString()}`);
  },
  impact: (apiId: string, input: { fromVersionId?: string; toVersionId?: string; withAi?: boolean }) =>
    post<ApiVersionImpactResponse>(`/api-defs/${enc(apiId)}/versions/impact`, input),
};
