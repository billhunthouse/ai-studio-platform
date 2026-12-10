import { useState } from "react";
import { integrationsApi } from "@/api";
import type { DefectSystem, Webhook } from "@/api/integrations";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Select, Table, Tag } from "@/components/ui";

const EVENTS = ["任务完成", "任务失败", "缺陷新增"];
const DS_TYPES = ["Jira", "禅道", "自研 Webhook"];

/** 事件回调（Webhook）：登记 + 投递记录 + 重投 */
export function WebhookPanel() {
  const { data: hooks, reload } = useAsync(() => integrationsApi.webhooks(), [], [] as Webhook[]);
  const { data: deliveries, reload: reloadDeliveries } = useAsync(() => integrationsApi.deliveries(), [], [] as import("@/api/integrations").WebhookDelivery[]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", url: "", events: ["任务失败"] as string[] });
  const [createdSecret, setCreatedSecret] = useState("");
  const { toast } = useApp();

  const create = async () => {
    if (!form.url.trim()) { toast("请填写回调 URL"); return; }
    const hook = await integrationsApi.createWebhook(form);
    setCreatedSecret(hook.secret);
    setForm({ name: "", url: "", events: ["任务失败"] });
    reload();
    toast("回调已登记，密钥仅本次完整展示");
  };

  return (
    <div className="space-y-4">
      <Card title="事件回调（Webhook）" extra={<Btn size="sm" onClick={() => setOpen(true)}>+ 登记回调</Btn>}>
        {createdSecret && (
          <div className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-800">
            签名密钥（仅本次完整展示，请保存）：<code className="font-mono">{createdSecret}</code>
            <Btn v="ghost" size="sm" className="ml-2" onClick={() => setCreatedSecret("")}>知道了</Btn>
          </div>
        )}
        {hooks.length === 0 ? (
          <Empty title="暂无事件回调" description="登记回调 URL 后，平台事件（任务完成/失败、缺陷新增）会以 HMAC-SHA256 签名 POST 推送到你的系统。" />
        ) : (
          <Table
            cols={["名称", "回调 URL", "订阅事件", "密钥", "状态", "操作"]}
            rows={hooks.map((h) => [
              h.name,
              <code key="u" className="text-[11px]">{h.url}</code>,
              h.events.join("、"),
              <code key="s" className="text-[11px]">{h.secret}</code>,
              h.status,
            ])}
            actions={(i) => (
              <Btn v="danger" size="sm" onClick={async () => {
                if (!confirmDelete(hooks[i].name)) return;
                await integrationsApi.deleteWebhook(hooks[i].id);
                reload();
                toast("回调已删除");
              }}>删除</Btn>
            )}
          />
        )}
      </Card>

      <Card title="投递记录" extra={<Btn v="ghost" size="sm" onClick={() => reloadDeliveries()}>刷新</Btn>}>
        {deliveries.length === 0 ? (
          <Empty text="暂无投递记录" />
        ) : (
          <Table
            cols={["时间", "事件", "回调", "响应码", "耗时", "结果", "操作"]}
            rows={deliveries.slice(0, 20).map((d) => [
              d.at,
              d.event,
              d.webhookName,
              String(d.statusCode || "—"),
              `${d.durationMs}ms`,
              <Tag key="r" t={d.ok ? "成功" : "失败"} c={d.ok ? "green" : "red"} dot={false} />,
            ])}
            actions={(i) => (
              <Btn v="ghost" size="sm" onClick={async () => {
                await integrationsApi.retryDelivery(deliveries[i].id);
                reloadDeliveries();
                toast("已重投");
              }}>重投</Btn>
            )}
          />
        )}
      </Card>

      <Modal open={open} title="登记事件回调" onClose={() => setOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={() => void create()}>登记</Btn></>}>
        <div className="space-y-3">
          <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如：CI 群通知" autoFocus /></Field>
          <Field label="回调 URL" hint="平台以 POST + X-Hub-Signature-256 签名头推送">
            <Input className="w-full font-mono" value={form.url} onChange={(e) => setForm({ ...form, url: e.target.value })} placeholder="https://..." />
          </Field>
          <Field label="订阅事件" as="div">
            <div className="mt-1 flex gap-3">
              {EVENTS.map((ev) => (
                <label key={ev} className="flex items-center gap-1.5 text-[12px]">
                  <input type="checkbox" checked={form.events.includes(ev)}
                    onChange={(e) => setForm({ ...form, events: e.target.checked ? [...form.events, ev] : form.events.filter((x) => x !== ev) })} />
                  {ev}
                </label>
              ))}
            </div>
          </Field>
        </div>
      </Modal>
    </div>
  );
}

/** 外部缺陷系统登记 */
export function DefectSystemPanel() {
  const { data: systems, reload } = useAsync(() => integrationsApi.defectSystems(), [], [] as DefectSystem[]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", type: DS_TYPES[2], baseUrl: "", credentialRef: "" });
  const { toast } = useApp();

  const create = async () => {
    if (!form.name.trim() || !form.baseUrl.trim()) { toast("请填写名称与地址"); return; }
    await integrationsApi.createDefectSystem(form);
    setOpen(false);
    setForm({ name: "", type: DS_TYPES[2], baseUrl: "", credentialRef: "" });
    reload();
    toast("缺陷系统已登记");
  };

  return (
    <Card title="外部缺陷系统" extra={<Btn size="sm" onClick={() => setOpen(true)}>+ 登记系统</Btn>}>
      {systems.length === 0 ? (
        <Empty title="暂无外部缺陷系统" description="登记后，缺陷「确认转正」时会把摘要单向推送到外部系统（Jira/禅道/自研 Webhook）。凭据请先在「数据工厂 → 环境台账」登记，此处只引用变量名。" />
      ) : (
        <Table
          cols={["名称", "类型", "地址", "凭据引用", "状态", "操作"]}
          rows={systems.map((s) => [s.name, s.type, <code key="u" className="text-[11px]">{s.baseUrl}</code>, s.credentialRef || "—", s.status])}
          actions={(i) => (
            <Btn v="danger" size="sm" onClick={async () => {
              if (!confirmDelete(systems[i].name)) return;
              await integrationsApi.deleteDefectSystem(systems[i].id);
              reload();
              toast("已删除");
            }}>删除</Btn>
          )}
        />
      )}

      <Modal open={open} title="登记外部缺陷系统" onClose={() => setOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={() => void create()}>登记</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></Field>
            <Field label="类型"><Select opts={DS_TYPES} className="w-full" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })} /></Field>
          </div>
          <Field label="地址"><Input className="w-full font-mono" value={form.baseUrl} onChange={(e) => setForm({ ...form, baseUrl: e.target.value })} placeholder="https://..." /></Field>
          <Field label="凭据引用" hint="环境台账中的凭据变量名，不填明文">
            <Input className="w-full" value={form.credentialRef} onChange={(e) => setForm({ ...form, credentialRef: e.target.value })} placeholder="如：zt-token" />
          </Field>
        </div>
      </Modal>
    </Card>
  );
}
