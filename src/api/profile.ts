import { get, post, put } from "./http";
import type { ApiKey, Asset, CodexQuota, UserLLMConfig, UserProfile } from "./types";

export const profileApi = {
  codexQuota: () => get<CodexQuota>("/profile/codex-quota"),
  get: () => get<UserProfile>("/profile"),
  update: (patch: Partial<UserProfile>) => put<UserProfile>("/profile", patch),
  changePassword: (oldPassword: string, newPassword: string) =>
    post<null>("/profile/password", { oldPassword, newPassword }),
  assets: () => get<Asset[]>("/profile/assets"),
  /** 登记产物元数据（对话产物只存来源坐标，不重复存内容） */
  registerAsset: (body: { name: string; type: string; project?: string; size?: string; sourceConversationId?: string; sourceMessageId?: string; sourceBlock?: string }) =>
    post<Asset>("/profile/assets", body),
  apiKeys: () => get<ApiKey[]>("/profile/keys"),
  createKey: (name: string) => post<{ record: ApiKey; secret: string }>("/profile/keys", { name }),
  revokeKey: (id: string) => post<ApiKey[]>(`/profile/keys/${encodeURIComponent(id)}/revoke`),
  llmConfig: () => get<UserLLMConfig>("/auth/me/llm-config"),
  saveLLMConfig: (patch: { model?: string; apiKey?: string; baseUrl?: string }) =>
    put<UserLLMConfig>("/auth/me/llm-config", patch),
};
