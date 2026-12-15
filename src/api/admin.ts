import { del, get, post, put } from "./http";
import type {
  AuditLog,
  HealthService,
  MessageTemplate,
  ModelProvider,
  NotificationChannel,
  NotificationDelivery,
  PlatformUser,
  RoutingRule,
  TemplateList,
} from "./types";

/** 后端把模板与元信息平铺返回，这里收成 { templates, meta } 便于页面消费。 */
type RawTemplateList = {
  templates: MessageTemplate[];
  events: string[];
  channelTypes: string[];
  vars: string[];
};

export type TemplateInput = {
  event: string;
  channelType: string;
  titleTpl: string;
  bodyTpl: string;
  enabled?: boolean;
};

export const adminApi = {
  providers: () => get<ModelProvider[]>("/admin/providers"),
  addProvider: (input: { name: string; models: string; apiKey: string; baseUrl: string }) =>
    post<ModelProvider>("/admin/providers", input),
  updateProvider: (id: string, patch: Partial<ModelProvider>) =>
    put<ModelProvider[]>(`/admin/providers/${encodeURIComponent(id)}`, patch),
  testProvider: (id: string) => post<ModelProvider[]>(`/admin/providers/${encodeURIComponent(id)}/test`),
  routing: () => get<RoutingRule[]>("/admin/routing"),
  saveRouting: (rules: RoutingRule[]) => put<RoutingRule[]>("/admin/routing", { rules }),
  users: () => get<PlatformUser[]>("/admin/users"),
  addUser: (input: { email: string; role: string }) =>
    post<{ invite: { id: string; email: string; role: string }; link: string; token: string }>("/admin/users", input),
  toggleUser: (id: string) => post<PlatformUser[]>(`/admin/users/${encodeURIComponent(id)}/toggle`),
  health: () => get<HealthService[]>("/admin/health"),
  checkHealth: () => post<HealthService[]>("/admin/health/check"),
  channels: () => get<NotificationChannel[]>("/admin/channels"),
  addChannel: (input: { name: string; type: string; event: string; target: string }) =>
    post<NotificationChannel[]>("/admin/channels", input),
  toggleChannel: (id: string) => post<NotificationChannel[]>(`/admin/channels/${encodeURIComponent(id)}/toggle`),
  deleteChannel: (id: string) => del<unknown>(`/admin/channels/${encodeURIComponent(id)}`),
  testChannel: (id: string) => post<NotificationDelivery>(`/admin/channels/${encodeURIComponent(id)}/test`),
  notificationSettings: () => get<{ enabled: boolean }>("/admin/notification-settings"),
  saveNotificationSettings: (enabled: boolean) =>
    put<{ enabled: boolean }>("/admin/notification-settings", { enabled }),
  notificationDeliveries: () => get<NotificationDelivery[]>("/admin/notification-deliveries"),
  retryDelivery: (id: string) =>
    post<NotificationDelivery>(`/admin/notification-deliveries/${encodeURIComponent(id)}/retry`),

  // ---- 消息模板（row39）----
  templates: async (): Promise<TemplateList> => {
    const raw = await get<RawTemplateList>("/admin/templates");
    return {
      templates: raw.templates ?? [],
      meta: {
        events: raw.events ?? [],
        channelTypes: raw.channelTypes ?? [],
        vars: raw.vars ?? [],
      },
    };
  },
  createTemplate: (input: TemplateInput) => post<MessageTemplate>("/admin/templates", input),
  updateTemplate: (id: string, input: TemplateInput) =>
    put<MessageTemplate>(`/admin/templates/${encodeURIComponent(id)}`, input),
  deleteTemplate: (id: string) => del<unknown>(`/admin/templates/${encodeURIComponent(id)}`),
  previewTemplate: (id: string, context: Record<string, string>) =>
    post<{ title: string; body: string }>(`/admin/templates/${encodeURIComponent(id)}/preview`, { context }),
  previewDraft: (input: TemplateInput & { context: Record<string, string> }) =>
    post<{ title: string; body: string }>("/admin/templates/preview", input),
  resetTemplates: () => post<{ restored: string[] }>("/admin/templates/reset"),

  audits: () => get<AuditLog[]>("/admin/audits"),
  audit: (id: string) => get<AuditLog>(`/admin/audits/${encodeURIComponent(id)}`),
};
