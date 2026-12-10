import { del, get, post } from "./http";

export interface Webhook {
  id: string;
  name: string;
  url: string;
  events: string[];
  secret: string;
  status: string;
}

export interface WebhookDelivery {
  id: string;
  webhookId: string;
  webhookName: string;
  event: string;
  ok: boolean;
  statusCode: number;
  durationMs: number;
  error?: string;
  at: string;
}

export interface DefectSystem {
  id: string;
  name: string;
  type: string;
  baseUrl: string;
  credentialRef: string;
  status: string;
}

export const integrationsApi = {
  webhooks: () => get<Webhook[]>("/integrations/webhooks"),
  createWebhook: (body: { name: string; url: string; events: string[] }) => post<Webhook>("/integrations/webhooks", body),
  deleteWebhook: (id: string) => del<unknown>(`/integrations/webhooks/${encodeURIComponent(id)}`),
  deliveries: () => get<WebhookDelivery[]>("/integrations/webhook-deliveries"),
  retryDelivery: (id: string) => post<WebhookDelivery>(`/integrations/webhook-deliveries/${encodeURIComponent(id)}/retry`),
  defectSystems: () => get<DefectSystem[]>("/integrations/defect-systems"),
  createDefectSystem: (body: { name: string; type: string; baseUrl: string; credentialRef?: string }) =>
    post<DefectSystem>("/integrations/defect-systems", body),
  deleteDefectSystem: (id: string) => del<unknown>(`/integrations/defect-systems/${encodeURIComponent(id)}`),
};
