import { del, get, patch, post, put } from "./http";
import type { ChatConfig, ChatMessage, Conversation } from "./types";

export const aiApi = {
  conversations: () => get<Conversation[]>("/ai/conversations"),
  config: () => get<ChatConfig>("/ai/config"),
  /** 内建 Agent 工具（地基二缺陷工具集） */
  tools: () => get<{ name: string; description: string; scope: string; tags: string[] }[]>("/agent/tools"),
  saveConfig: (config: ChatConfig) => put<ChatConfig>("/ai/config", config),
  createConversation: (title = "新会话") => post<Conversation>("/ai/conversations", { title }),
  renameConversation: (id: string, title: string) => patch<Conversation[]>(`/ai/conversations/${encodeURIComponent(id)}`, { title }),
  removeConversation: (id: string) => del<Conversation[]>(`/ai/conversations/${encodeURIComponent(id)}`),
  /** 更新确认卡状态（提交/跳过/挂起），刷新后可恢复 */
  patchConfirm: (conversationId: string, messageId: string, status: "pending" | "submitted" | "skipped", parked?: boolean) =>
    patch<import("./types").ConfirmCard>(`/ai/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/confirm`, { status, parked }),
  async send(conversationId: string, text: string) {
    const id = conversationId || (await post<Conversation>("/ai/conversations", { title: text.slice(0, 16) })).id;
    return post<{ conversationId: string; userMessage: ChatMessage; message: ChatMessage }>(
      `/ai/conversations/${encodeURIComponent(id)}/messages`,
      { text },
    );
  },
};
