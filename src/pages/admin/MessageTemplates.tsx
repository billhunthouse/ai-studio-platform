import { useMemo, useState } from "react";
import { adminApi } from "@/api";
import type { MessageTemplate, TemplateMeta } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { Btn, Card, Empty, Field, Input, Modal, Select, Switch, Table, Tag } from "@/components/ui";

const EMPTY_META: TemplateMeta = { events: [], channelTypes: [], vars: [] };

/** 编辑态：新建时 id 为空串。 */
type Draft = {
  id: string;
  event: string;
  channelType: string;
  titleTpl: string;
  bodyTpl: string;
  enabled: boolean;
  builtin: boolean;
};

const BLANK: Draft = {
  id: "", event: "*", channelType: "*",
  titleTpl: "", bodyTpl: "", enabled: true, builtin: false,
};

/** 消息模板：按事件 × 渠道维护标题/正文，支持变量与实时预览。 */
export function MessageTemplates() {
  const { data, reload } = useAsync(
    () => adminApi.templates(), [], { templates: [] as MessageTemplate[], meta: EMPTY_META });
  const meta = data.meta ?? EMPTY_META;
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Draft>(BLANK);
  const [preview, setPreview] = useState<{ title: string; body: string } | null>(null);
  const [query, setQuery] = useState("");
  const { toast } = useApp();

  const eventOpts = useMemo(() => ["全部事件（通配）", ...meta.events], [meta.events]);
  const channelOpts = useMemo(() => ["全部渠道（通配）", ...meta.channelTypes], [meta.channelTypes]);

  const list = data.templates.filter((t) =>
    !query || t.id.includes(query) || t.event.includes(query)
    || t.channelType.includes(query) || t.titleTpl.includes(query));

  const openNew = () => { setDraft(BLANK); setPreview(null); setOpen(true); };
  const openEdit = (t: MessageTemplate) => {
    setDraft({ ...t });
    setPreview(null);
    setOpen(true);
  };

  const save = async () => {
    if (!draft.titleTpl.trim() && !draft.bodyTpl.trim()) {
      toast("标题模板与正文模板不能同时为空");
      return;
    }
    const payload = {
      event: draft.event, channelType: draft.channelType,
      titleTpl: draft.titleTpl, bodyTpl: draft.bodyTpl, enabled: draft.enabled,
    };
    try {
      if (draft.id) await adminApi.updateTemplate(draft.id, payload);
      else await adminApi.createTemplate(payload);
      setOpen(false);
      reload();
      toast(draft.id ? "模板已更新" : "模板已创建");
    } catch (e) { toast(`保存失败：${(e as Error).message}`); }
  };

  const remove = async (t: MessageTemplate) => {
    if (t.builtin) { toast("内置模板不可删除，可停用"); return; }
    if (!confirmDelete(t.id)) return;
    try { await adminApi.deleteTemplate(t.id); reload(); toast("模板已删除"); }
    catch (e) { toast(`删除失败：${(e as Error).message}`); }
  };

  const toggle = async (t: MessageTemplate) => {
    try {
      await adminApi.updateTemplate(t.id, {
        event: t.event, channelType: t.channelType,
        titleTpl: t.titleTpl, bodyTpl: t.bodyTpl, enabled: !t.enabled,
      });
      reload();
      toast(t.enabled ? "模板已停用" : "模板已启用");
    } catch (e) { toast(`更新失败：${(e as Error).message}`); }
  };

  /** 预览：已保存的走服务端渲染，编辑中的走即时渲染，都不真发。 */
  const doPreview = async () => {
    const ctx: Record<string, string> = {
      event: draft.event === "*" ? "任务失败" : draft.event,
      title: "接口回归 · 第 3 轮",
      project: "电商核心系统",
      detail: "12 条断言不通过，其中 3 条超时",
      time: new Date().toLocaleString("zh-CN"),
      taskId: "T-20261211-01",
      status: "失败",
      url: "http://127.0.0.1:8443/project/ecommerce/api",
    };
    try {
      if (draft.id) {
        setPreview(await adminApi.previewTemplate(draft.id, ctx));
      } else {
        setPreview(await adminApi.previewDraft({ ...draft, context: ctx }));
      }
    } catch (e) { toast(`预览失败：${(e as Error).message}`); }
  };

  const resetAll = async () => {
    if (!confirmDelete("全部内置模板文案（自定义模板不受影响）")) return;
    try { await adminApi.resetTemplates(); reload(); toast("内置模板已恢复出厂文案"); }
    catch (e) { toast(`恢复失败：${(e as Error).message}`); }
  };

  return (
    <Card
      title="消息模板"
      extra={
        <div className="flex gap-2">
          <Btn v="ghost" size="sm" onClick={() => void resetAll()}>恢复内置</Btn>
          <Btn size="sm" onClick={openNew}>+ 新建模板</Btn>
        </div>
      }
    >
      <div className="mb-3 flex items-center gap-2">
        <Input className="w-64" placeholder="搜索模板 id / 事件 / 渠道" value={query}
          onChange={(e) => setQuery(e.target.value)} />
        <span className="text-[11px] text-ink-500">
          可用变量：{meta.vars.map((v) => `$${v}`).join(" ")}
        </span>
      </div>

      {list.length === 0 ? (
        <Empty text="暂无消息模板" />
      ) : (
        <Table
          cols={["模板 ID", "触发事件", "渠道类型", "标题模板", "状态", "来源"]}
          rows={list.map((t) => [
            <code key="i" className="text-[11px]">{t.id}</code>,
            t.event === "*" ? <span key="e" className="text-ink-500">全部事件</span> : t.event,
            t.channelType === "*" ? <span key="c" className="text-ink-500">全部渠道</span> : t.channelType,
            <span key="t" className="text-[12px]">{t.titleTpl || <em className="text-ink-400">（空）</em>}</span>,
            <Tag key="s" t={t.enabled ? "启用" : "停用"} c={t.enabled ? "green" : "gray"} dot={false} />,
            <Tag key="b" t={t.builtin ? "内置" : "自定义"} c={t.builtin ? "blue" : "gray"} dot={false} />,
          ])}
          actions={(i) => (
            <>
              <Btn v="ghost" size="sm" onClick={() => openEdit(list[i])}>编辑</Btn>
              <Btn v="ghost" size="sm" onClick={() => void toggle(list[i])}>
                {list[i].enabled ? "停用" : "启用"}
              </Btn>
              <Btn v="danger" size="sm" disabled={list[i].builtin}
                onClick={() => void remove(list[i])}>删除</Btn>
            </>
          )}
        />
      )}

      <Modal
        open={open}
        title={draft.id ? `编辑模板 · ${draft.id}` : "新建消息模板"}
        onClose={() => setOpen(false)}
        footer={
          <>
            <Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn>
            <Btn v="ghost" onClick={() => void doPreview()}>预览渲染</Btn>
            <Btn onClick={() => void save()}>保存</Btn>
          </>
        }
      >
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label="触发事件">
              <Select className="w-full"
                opts={eventOpts}
                value={draft.event === "*" ? eventOpts[0] : draft.event}
                onChange={(e) => setDraft({
                  ...draft,
                  event: e.target.value === eventOpts[0] ? "*" : e.target.value,
                })} />
            </Field>
            <Field label="渠道类型">
              <Select className="w-full"
                opts={channelOpts}
                value={draft.channelType === "*" ? channelOpts[0] : draft.channelType}
                onChange={(e) => setDraft({
                  ...draft,
                  channelType: e.target.value === channelOpts[0] ? "*" : e.target.value,
                })} />
            </Field>
          </div>

          <Field label="标题模板" hint="用于邮件主题与企业微信首行">
            <Input className="w-full font-mono" value={draft.titleTpl}
              placeholder="例如：$event · $title"
              aria-label="标题模板"
              onChange={(e) => setDraft({ ...draft, titleTpl: e.target.value })} />
          </Field>

          <Field label="正文模板" hint="支持 $event $title $project $detail $time $taskId $status $url">
            <textarea
              className="h-32 w-full rounded-md border border-ink-200 bg-ink-0 p-2 font-mono text-[12px] leading-5 outline-none focus:border-brand"
              value={draft.bodyTpl}
              placeholder={"例如：\n【$event】$title\n项目：$project\n$detail\n时间：$time"}
              aria-label="正文模板"
              onChange={(e) => setDraft({ ...draft, bodyTpl: e.target.value })}
            />
          </Field>

          <div className="flex items-center gap-2">
            <Switch checked={draft.enabled} onChange={(v) => setDraft({ ...draft, enabled: v })} label="启用" />
            <span className="text-[11px] text-ink-500">停用后该模板不参与匹配，回落下一优先级</span>
          </div>

          {preview && (
            <div className="rounded-md border border-ink-200 bg-ink-50 p-3">
              <div className="mb-1 text-[11px] font-medium text-ink-600">预览（未真实发送）</div>
              <div className="mb-2 text-[13px] font-medium">{preview.title || "（无标题）"}</div>
              <pre className="whitespace-pre-wrap text-[12px] leading-5 text-ink-700">{preview.body}</pre>
            </div>
          )}
        </div>
      </Modal>
    </Card>
  );
}
