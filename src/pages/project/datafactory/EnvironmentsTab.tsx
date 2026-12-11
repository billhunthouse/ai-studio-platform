import { useState } from "react";
import { dataFactoryApi } from "@/api";
import type { LedgerEnv } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Table, Tag } from "@/components/ui";

const EMPTY = {
  envId: "", name: "", baseUrl: "", purpose: "", owner: "", baselineVersion: "",
  adminUser: "", adminPass: "", cPhone: "", cSms: "",
  dbUrl: "", redisUrl: "", mqType: "", mqUrl: "", mqUser: "", mqPass: "",
};

/** 环境台账：用途 / owner / 数据基线版本 / 凭证（密文落库）——对应 QA 文档 §4.6 */
export function EnvironmentsTab({ envs, reload }: { envs: LedgerEnv[]; reload: () => void }) {
  const { toast } = useApp();
  // 外部引导直达：?create=1 直接打开登记表单（凭据纪律：对话提示条引导至此）
  const [open, setOpen] = useState(() => new URLSearchParams(window.location.search).get("create") === "1");
  const [form, setForm] = useState({ ...EMPTY });
  const [busy, setBusy] = useState(false);

  const save = async () => {
    if (!form.name.trim() || !form.baseUrl.trim()) { toast("请填写名称与环境地址"); return; }
    setBusy(true);
    try {
      const payload = Object.fromEntries(
        Object.entries(form).map(([k, v]) => [k, v.trim() === "" ? undefined : v.trim()]),
      );
      await dataFactoryApi.saveEnvironment(payload as never);
      setOpen(false);
      setForm({ ...EMPTY });
      reload();
      toast("环境已登记（凭证加密存储）");
    } catch (err) {
      toast(err instanceof Error ? err.message : "保存失败");
    } finally {
      setBusy(false);
    }
  };

  const remove = async (env: LedgerEnv) => {
    if (!window.confirm(`删除环境「${env.name}」？`)) return;
    await dataFactoryApi.removeEnvironment(env.id);
    reload();
    toast("环境已删除");
  };

  /** 编辑已有环境：连接/凭证不回显，留空即保持原值（后端合并凭证）。 */
  const edit = (env: LedgerEnv) => {
    setForm({
      ...EMPTY,
      envId: env.id,
      name: env.name,
      baseUrl: env.baseUrl,
      purpose: env.purpose || "",
      owner: env.owner || "",
      baselineVersion: env.baselineVersion || "",
    });
    setOpen(true);
  };

  return (
    <Card
      title="环境台账"
      extra={<Btn onClick={() => setOpen(true)}>登记环境</Btn>}
    >
      <div className="mb-3 text-[11px] text-ink-500">凭据加密存储、不回显；脚本与接口调试中用 ${"{变量名}"} 引用同名凭据。</div>
      <Table
        cols={["名称", "地址", "用途", "负责人", "数据基线", "中间件", "凭证", "操作"]}
        rows={envs.map((e) => [
          e.name,
          <span key="u" className="font-mono text-[11px]">{e.baseUrl}</span>,
          e.purpose || "—",
          e.owner || "—",
          e.baselineVersion || "—",
          <span key="mw" className="flex flex-wrap gap-1">
            <Tag t={e.hasRedis ? "Redis" : "Redis 未配"} c={e.hasRedis ? "green" : "gray"} dot={false} />
            <Tag t={e.hasMq ? (e.mqType || "MQ") : "MQ 未配"} c={e.hasMq ? "green" : "gray"} dot={false} />
          </span>,
          <Tag key="c" t={e.hasCredentials ? "已配置" : "未配置"} c={e.hasCredentials ? "green" : "gray"} dot={false} />,
          <span key="actions" className="flex gap-1">
            <Btn v="secondary" size="sm" onClick={() => edit(e)}>编辑</Btn>
            <Btn v="danger" size="sm" onClick={() => void remove(e)}>删除</Btn>
          </span>,
        ])}
      />
      {envs.length === 0 && (
        <div className="px-4 py-6 text-center text-xs text-ink-400">
          尚未登记环境：未配置时执行器回落演示环境（127.0.0.1:8086）。
        </div>
      )}

      <Modal open={open} title={form.envId ? "编辑被测环境" : "登记被测环境"}
        onClose={() => { setOpen(false); setForm({ ...EMPTY }); }}>
        <div className="grid grid-cols-2 gap-3">
          <Field label="名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="地址（http/https）"><Input className="w-full" value={form.baseUrl} onChange={(e) => setForm({ ...form, baseUrl: e.target.value })} placeholder="http://10.0.0.8:8080" /></Field>
          <Field label="用途"><Input className="w-full" value={form.purpose} onChange={(e) => setForm({ ...form, purpose: e.target.value })} placeholder="回归 / 预发验证" /></Field>
          <Field label="负责人"><Input className="w-full" value={form.owner} onChange={(e) => setForm({ ...form, owner: e.target.value })} /></Field>
          <Field label="数据基线版本"><Input className="w-full" value={form.baselineVersion} onChange={(e) => setForm({ ...form, baselineVersion: e.target.value })} placeholder="v3" /></Field>
          <div />
          <Field label="管理端账号"><Input className="w-full" value={form.adminUser} onChange={(e) => setForm({ ...form, adminUser: e.target.value })} /></Field>
          <Field label="管理端密码"><Input className="w-full" type="password" value={form.adminPass} onChange={(e) => setForm({ ...form, adminPass: e.target.value })} /></Field>
          <Field label="C 端手机号"><Input className="w-full" value={form.cPhone} onChange={(e) => setForm({ ...form, cPhone: e.target.value })} /></Field>
          <Field label="C 端验证码"><Input className="w-full" value={form.cSms} onChange={(e) => setForm({ ...form, cSms: e.target.value })} /></Field>
        </div>
        <div className="mt-3 border-t border-ink-100 pt-3">
          <div className="mb-2 text-[11px] font-medium text-ink-700">中间件校验（数据库 / Redis / MQ）</div>
          <div className="grid grid-cols-2 gap-3">
            <Field label="只读库连接" hint="dbUrl，DB 落库校验使用">
              <Input className="w-full font-mono text-[11px]" value={form.dbUrl} onChange={(e) => setForm({ ...form, dbUrl: e.target.value })}
                placeholder="postgresql://user:pass@127.0.0.1:5432/db" />
            </Field>
            <Field label="Redis 连接" hint="redis://[:password@]host:port/db">
              <Input className="w-full font-mono text-[11px]" value={form.redisUrl} onChange={(e) => setForm({ ...form, redisUrl: e.target.value })}
                placeholder="redis://127.0.0.1:6379/0" />
            </Field>
            <Field label="MQ 类型">
              <Input className="w-full" value={form.mqType} onChange={(e) => setForm({ ...form, mqType: e.target.value })}
                placeholder="rabbitmq / kafka" />
            </Field>
            <Field label="MQ 地址" hint="amqp:// 或 host:9092">
              <Input className="w-full font-mono text-[11px]" value={form.mqUrl} onChange={(e) => setForm({ ...form, mqUrl: e.target.value })}
                placeholder="amqp://guest:guest@127.0.0.1:5672/%2F" />
            </Field>
            <Field label="MQ 用户名"><Input className="w-full" value={form.mqUser} onChange={(e) => setForm({ ...form, mqUser: e.target.value })} /></Field>
            <Field label="MQ 密码"><Input className="w-full" type="password" value={form.mqPass} onChange={(e) => setForm({ ...form, mqPass: e.target.value })} /></Field>
          </div>
        </div>
        <div className="mt-4 flex items-center justify-between">
          <span className="text-[10px] text-ink-400">凭证与中间件连接均加密落库，列表不回显；留空的凭证项保持原值。</span>
          <Btn v="primary" disabled={busy} onClick={() => void save()}>{busy ? "保存中…" : "保存"}</Btn>
        </div>
      </Modal>
    </Card>
  );
}