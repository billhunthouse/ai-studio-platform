import { get, post } from "./http";
import type {
  CandidateClaim,
  RequirementDrift,
  RequirementSnapshotDocument,
  RequirementSnapshotSummary,
  RequirementVersion,
} from "./types";

const ROOT = "/requirement-recovery";

export const requirementRecoveryApi = {
  listSnapshots: () => get<RequirementSnapshotSummary[]>(`${ROOT}/snapshots`),
  createSnapshot: (input: { repository: string; commit: string; scanRunId?: string | null }) =>
    post<RequirementSnapshotSummary>(`${ROOT}/snapshots`, input),
  getSnapshot: (snapshotId: string) =>
    get<RequirementSnapshotDocument>(`${ROOT}/snapshots/${encodeURIComponent(snapshotId)}`),
  reviewClaim: (claimId: string, input: { status: "approved" | "rejected" | "needs_changes"; comment: string }) =>
    post<Pick<CandidateClaim, "id" | "reviewStatus"> & { reviewComment: string; reviewedAt: string | null }>(
      `${ROOT}/claims/${encodeURIComponent(claimId)}/review`, input,
    ),
  createVersion: (candidateId: string, requirementId?: string | null) =>
    post<RequirementVersion>(`${ROOT}/candidates/${encodeURIComponent(candidateId)}/versions`, { requirementId: requirementId || null }),
  listVersions: () => get<RequirementVersion[]>(`${ROOT}/versions`),
  compareDrifts: (fromSnapshotId: string, toSnapshotId: string) =>
    post<RequirementDrift[]>(`${ROOT}/drifts/compare`, { fromSnapshotId, toSnapshotId }),
  listDrifts: (fromSnapshotId?: string, toSnapshotId?: string) => {
    const params = new URLSearchParams();
    if (fromSnapshotId) params.set("fromSnapshotId", fromSnapshotId);
    if (toSnapshotId) params.set("toSnapshotId", toSnapshotId);
    const query = params.toString();
    return get<RequirementDrift[]>(`${ROOT}/drifts${query ? `?${query}` : ""}`);
  },
};
