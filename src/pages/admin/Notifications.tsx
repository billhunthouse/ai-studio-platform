import { useState } from "react";
import { adminApi } from "@/api";
import type { NotificationChannel, NotificationDelivery } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Select, Switch, Table, Tag, Toolbar } from "@/components/ui";
import { DefectSystemPanel } from "./IntegrationPanels";

const TYPES = ["飞书 Webhook", "企业微信", "邮件", "自定义 Webhook"];
const EVENTS = ["任务完成", "任务失败", "缺陷新增", "日报", "Token 告警", "评审邀请"];
const EMPTY = { name: "", type: TYPES[0], event: EVENTS[0], target: "" };

export function Notifications() {
  const { data, setData, reload } = useAsync(() => adminApi.channels(), [], [] as NotificationChannel[]);
  const { data: deliveries, reload: reloadDeliveries } = useAsync(
    () => adminApi.notificationDeliveries(), [], [] as NotificationDelivery[]);
  const { data: settings, setData: setSettings } = useAsync(
    () => adminApi.notificationSettings(), [], { enabled: true });
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [query, setQuery] = useState("");
  const [type, setType] = useState("全部类型");
  const { toast } = useApp();

  const list = data.filter((c) =>
    (type === "全部类型" || c.type === type) &&
    (!query || c.name.includes(query) || c.event.includes(query) || c.target.includes(query)));

  const create = async () => {
    if (!form.name.trim() || !form.target.trim()) { toast("请填写名称与接收地址"); return; }
    try {
      const next = await adminApi.addChannel(form);
      setData(next);
      setOpen(false);
      setForm(EMPTY);
      toast("通知渠道已添加");
    } catch (e) { toast(`添加失败：${(e as Error).message}`); }
  };

  const toggle = async (c: NotificationChannel) => {
    try { setData(await adminApi.toggleChannel(c.id)); toast("渠道状态已更新"); }
    catch (e) { toast(`更新失败：${(e as Error).message}`); }
  };

  const remove = async (c: NotificationChannel) => {
    if (!confirmDelete(c.name)) return;
    try { await adminApi.deleteChannel(c.id); reload(); toast("渠道已删除"); }
    catch (e) { toast(`删除失败：${(e as Error).message}`); }
  };

  /** 真实发送：结果由后端投递记录返回，成功/失败都如实展示。 */
  const sendTest = async (c: NotificationChannel) => {
    try {
      const rec = await adminApi.testChannel(c.id);
      reloadDeliveries();
      if (rec.ok) {
        const via = rec.channelType === "邮件" ? "邮件已提交投递" : `HTTP ${rec.statusCode}`;
        toast(`「${c.name}」测试消息已投递（${via}），详见投递记录`);
      } else {
        toast(`「${c.name}」投递失败：${rec.error || "目标不可达"}，详见投递记录`);
      }
    } catch (e) { toast(`测试发送失败：${(e as Error).message}`); }
  };

  const retry = async (d: NotificationDelivery) => {
    try {
      const rec = await adminApi.retryDelivery(d.id);
      reloadDeliveries();
      toast(rec.ok ? "重投成功" : `重投失败：${rec.error || "目标不可达"}`);
    } catch (e) { toast(`重投失败：${(e as Error).message}`); }
  };

  const saveSettings = async (enabled: boolean) => {
    try {
      setSettings(await adminApi.saveNotificationSettings(enabled));
      toast(enabled ? "已开启全局通知" : "已关闭全局通知，所有渠道静默");
    } catch (e) { toast(`开关保存失败：${(e as Error).message}`); }
  };

  return (
    <div className="space-y-4">
      <Card title="通知渠道" extra={<Btn size="sm" onClick={() => setOpen(true)}>+ 添加渠道</Btn>}>
        <Toolbar placeholder="搜索渠道/事件/地址" onSearch={setQuery}
          filters={<Select opts={["全部类型", ...TYPES]} value={type} onChange={(e) => setType(e.target.value)} />} />
        {list.length === 0 ? (
          <Empty text="暂无通知渠道" />
        ) : (
          <Table
            cols={["渠道", "类型", "触发事件", "接收地址", "来源", "状态"]}
            rows={list.map((c) => [
              c.name,
              c.type,
              c.event,
              <code key="t" className="text-[11px]">{c.target}</code>,
              <Tag key="s" t={c.source === "hook" ? "项目回调" : "平台渠道"} c={c.source === "hook" ? "blue" : "gray"} dot={false} />,
              <Tag key="st" t={c.status} c={c.status === "启用" ? "green" : "gray"} dot={false} />,
            ])}
            actions={(i) => (
              <>
                <Btn v="ghost" size="sm" onClick={() => void sendTest(list[i])}>发送测试</Btn>
                <Btn v="ghost" size="sm" onClick={() => void toggle(list[i])}>{list[i].status === "启用" ? "停用" : "启用"}</Btn>
                <Btn v="danger" size="sm" onClick={() => void remove(list[i])}>删除</Btn>
              </>
            )}
          />
        )}
        <div className="mt-3 flex items-center gap-2 text-xs text-ink-500">
          <Switch checked={settings.enabled} onChange={(v) => void saveSettings(v)} label="全局通知" />
          关闭后所有渠道（含事件回调）静默；开关持久化生效
        </div>
      </Card>

      <Card title="投递记录" extra={<Btn v="ghost" size="sm" onClick={() => reloadDeliveries()}>刷新</Btn>}>
        {deliveries.length === 0 ? (
          <Empty text="暂无投递记录，点击渠道的「发送测试」可立即产生一条" />
        ) : (
          <Table
            cols={["时间", "事件", "渠道", "类型", "响应码", "耗时", "结果", "操作"]}
            rows={deliveries.slice(0, 30).map((d) => [
              d.at,
              `${d.event}${d.test ? " · 测试" : ""}`,
              d.channelName,
              d.channelType,
              d.statusCode ? String(d.statusCode) : "—",
              `${d.durationMs}ms`,
              <span key="r" title={d.error}>
                <Tag t={d.ok ? "成功" : "失败"} c={d.ok ? "green" : "red"} dot={false} />
              </span>,
            ])}
            actions={(i) => (
              <Btn v="ghost" size="sm" onClick={() => void retry(deliveries[i])}>重投</Btn>
            )}
          />
        )}
      </Card>

      <Modal open={open} title="添加通知渠道" onClose={() => setOpen(false)}
        footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={() => void create()}>保存</Btn></>}>
        <div className="space-y-3">
          <Field label="渠道名称"><Input className="w-full" value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="类型"><Select opts={TYPES} className="w-full" value={form.type}
              onChange={(e) => setForm({ ...form, type: e.target.value })} /></Field>
            <Field label="触发事件"><Select opts={EVENTS} className="w-full" value={form.event}
              onChange={(e) => setForm({ ...form, event: e.target.value })} /></Field>
          </div>
          <Field label="接收地址" hint={form.type === "邮件" ? "邮箱地址；需在服务端配置 SMTP" : "Webhook URL（飞书/企微/自定义签名）"}>
            <Input className="w-full font-mono" value={form.target}
              onChange={(e) => setForm({ ...form, target: e.target.value })} />
          </Field>
          {form.type === "自定义 Webhook" && (
            <div className="rounded-md bg-ink-50 px-2 py-1.5 text-[11px] text-ink-500">
              平台会以 HMAC-SHA256 签名头（X-Hub-Signature-256）推送 JSON 载荷。
            </div>
          )}
        </div>
      </Modal>

      <DefectSystemPanel />
    </div>
  );
}
