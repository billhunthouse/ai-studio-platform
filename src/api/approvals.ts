import { get, post } from "./http";

export interface Approval {
  id: string;
  projectId: string;
  toolName: string;
  summary: string;
  operator: string;
  status: "待审批" | "已通过" | "已驳回" | "已消费";
  createdAt: string;
  reviewedBy?: string;
  reviewedAt?: string;
  rejectReason?: string;
  lastError?: string;
  result?: unknown;
}

export const approvalsApi = {
  list: (status?: string) => get<Approval[]>(`/approvals${status ? `?status=${encodeURIComponent(status)}` : ""}`),
  approve: (id: string) => post<Approval>(`/approvals/${encodeURIComponent(id)}/approve`),
  reject: (id: string, reason: string) => post<Approval>(`/approvals/${encodeURIComponent(id)}/reject`, { reason }),
  execute: (id: string) => post<Approval>(`/approvals/${encodeURIComponent(id)}/execute`),
};
