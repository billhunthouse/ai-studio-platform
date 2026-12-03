import { useState } from "react";
import { apiTestApi, tasksApi } from "@/api";
import type { ApiSuite } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { copyText } from "@/lib/copy";
import { Btn, Card, Field, Input, Modal, Table, Tag, Toolbar } from "@/components/ui";

export function ApiSuites() {
  const { data, setData, reload } = useAsync(() => apiTestApi.suites(), [], [] as ApiSuite[]);
  const { setDockOpen, toast } = useApp();
  const [running, setRunning] = useState<string | null>(null);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ name: "", cron: "0 2 * * *", count: "10" });
  const { data: exec } = useAsync(() => apiTestApi.executors().catch(() => null), [], null);

  /** 真实执行（地基一 W2）：服务端后台任务驱动，等待终态后刷新套件结果 */
  const run = async (suite: ApiSuite) => {
    setRunning(suite.id);
    setDockOpen(true);
    try {
      const task = await apiTestApi.runSuite(suite.id);
      const final = await tasksApi.waitDone(task.id);
      if (final.status !== "已完成") {
        toast(`套件「${suite.name}」执行未完成：${final.result ?? final.status}`);
      } else {
        toast(`套件「${suite.name}」执行完成：${final.result ?? ""}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "执行失败");
    } finally {
      setRunning(null);
      reload();
    }
  };

  const create = async () => {
    if (!form.name.trim()) { toast("请输入套件名称"); return; }
    const suite = await apiTestApi.createSuite({ name: form.name, cron: form.cron, count: Number(form.count) || 0 });
    setData([suite, ...data]);
    setOpen(false);
    setForm({ name: "", cron: "0 2 * * *", count: "10" });
    toast("套件已创建");
  };

  const copyCron = async (cron: string) => {
    toast((await copyText(cron)) ? `已复制 Cron：${cron}` : `Cron：${cron}`);
  };

  return (
    <>
      <Card>
        <Toolbar placeholder="搜索套件" filters={<span />}>
          <Btn onClick={() => setOpen(true)}>+ 新建套件</Btn>
        </Toolbar>
        <Table
          cols={["套件", "接口数", "Cron", "上次结果", "状态"]}
          rows={data.map((s) => [s.name, String(s.count), <code key="c" className="text-[11px]">{s.cron}</code>, s.lastResult, s.status])}
          actions={(i) => (
            <>
              <Btn v="ghost" disabled={running === data[i].id} onClick={() => run(data[i])}>{running === data[i].id ? "执行中…" : "立即执行"}</Btn>
              <Btn v="ghost" onClick={() => copyCron(data[i].cron)}>复制 Cron</Btn>
            </>
          )}
        />
      </Card>

      <Modal open={open} title="新建套件" onClose={() => setOpen(false)} footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn onClick={create}>创建</Btn></>}>
        <div className="space-y-3">
          <Field label="套件名称"><Input className="w-full" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="例如：夜间全量回归" autoFocus /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Cron 表达式" hint="分 时 日 月 周"><Input className="w-full font-mono" value={form.cron} onChange={(e) => setForm({ ...form, cron: e.target.value })} /></Field>
            <Field label="接口数"><Input className="w-full" value={form.count} onChange={(e) => setForm({ ...form, count: e.target.value })} /></Field>
          </div>
        </div>
      </Modal>

      {/* 执行器插件（SPI）：框架可插拔，展示已注册能力 */}
      <Card title="执行器插件"
        extra={<span className="text-[10px] text-ink-400">
          {exec ? `${exec.stats.available}/${exec.stats.total} 可用 · ${exec.note}` : ""}
        </span>}>
        <div className="grid gap-2 md:grid-cols-3">
          {(exec?.items ?? []).map((p) => (
            <div key={p.key} className="rounded-lg border border-line px-3 py-2.5">
              <div className="flex items-center gap-2">
                <span className={`h-1.5 w-1.5 rounded-full ${p.available ? "bg-emerald-500" : "bg-ink-300"}`} />
                <span className="text-[12px] font-medium text-ink-800">{p.label}</span>
                <Tag t={p.framework} c="gray" dot={false} />
              </div>
              <div className="mt-1 text-[10px] leading-4 text-ink-500">{p.desc}</div>
              <div className="mt-1 flex flex-wrap gap-1">
                {p.caseTypes.map((t) => (
                  <span key={t} className="rounded bg-ink-100 px-1.5 py-0.5 font-mono text-[9px] text-ink-600">{t}</span>
                ))}
                {!p.available && <span className="text-[9px] text-amber-600">依赖缺失，暂不可用</span>}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </>
  );
}
