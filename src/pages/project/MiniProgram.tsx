import { useState } from "react";
import { testcasesApi } from "@/api";
import { get } from "@/api/http";
import type { TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Stat, Table, Tag } from "@/components/ui";

interface MpStatus {
  projects: Array<{ repoId: string; name: string; path: string; platforms: string[] }>;
  cli: { configured: boolean; path: string; hint: string };
  executor: { key: string; available: boolean };
  cases: { total: number; executed: number };
}

/** 小程序测试：工程/环境检测 + 用例列表 + 执行接入位（环境未就绪时明确提示，不伪造结果） */
export function MiniProgram() {
  const { toast } = useApp();
  const [busy, setBusy] = useState("");
  const [hints, setHints] = useState<Record<string, string[]>>({});
  const { data: status } = useAsync(
    () => get<MpStatus>("/mp/status").catch(() => null), [], null as MpStatus | null);
  const { data: cases, reload } = useAsync(
    () => testcasesApi.list().catch(() => []), [], [] as TestCase[]);
  const mpCases = cases.filter((c) => c.caseType === "mp");

  const run = async (c: TestCase) => {
    setBusy(c.id);
    try {
      const r = await get<{ verdict: string; detail: string; hint?: string[] }>(`/mp/run/${c.id}`);
      toast(`${c.id}：${r.verdict} —— ${r.detail}`);
      if (r.hint) setHints((prev) => ({ ...prev, [c.id]: r.hint! }));
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "执行失败");
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3 md:grid-cols-4">
        <Stat label="小程序工程" value={status?.projects.length ?? 0} />
        <Stat label="CLI 环境" value={status?.cli.configured ? "已配置" : "未配置"} />
        <Stat label="用例" value={status?.cases.total ?? mpCases.length} />
        <Stat label="已执行" value={status?.cases.executed ?? 0} />
      </div>

      <Card title="工程与执行环境"
        extra={<span className="text-[10px] text-ink-400">依赖微信开发者工具 CLI（miniprogram-automator）</span>}>
        {!status ? (
          <Empty text="检测中…" />
        ) : (
          <div className="space-y-3">
            <div className="grid gap-2 md:grid-cols-2">
              <div className="rounded-lg border border-line px-3 py-2.5">
                <div className="mb-1 flex items-center gap-2 text-[11px] font-medium text-ink-600">
                  CLI 环境
                  <Tag t={status.cli.configured ? "已配置" : "未配置"} c={status.cli.configured ? "green" : "amber"} dot={false} />
                </div>
                <div className="font-mono text-[10px] text-ink-500">{status.cli.path || "—"}</div>
                <div className="mt-1 text-[10px] leading-4 text-ink-400">{status.cli.hint}</div>
              </div>
              <div className="rounded-lg border border-line px-3 py-2.5">
                <div className="mb-1 text-[11px] font-medium text-ink-600">检测到的小程序工程</div>
                {status.projects.length === 0 ? (
                  <div className="text-[10px] text-ink-400">未检测到（需 project.config.json / app.json / uni-app mp-weixin）</div>
                ) : (
                  status.projects.map((p) => (
                    <div key={p.repoId} className="text-[11px] text-ink-600">{p.name} <span className="font-mono text-[10px] text-ink-400">{p.path}</span></div>
                  ))
                )}
              </div>
            </div>
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[10px] leading-5 text-ink-500">
              本期为接入位：执行能力取决于本机环境，未就绪时执行按钮会给出明确指引，不产生伪造结果。
              用例可由「需求管理 → 从代码挖掘」同步生成（检测到小程序工程时）。
            </div>
          </div>
        )}
      </Card>

      <Card title="小程序用例" extra={<span className="text-[10px] text-ink-400">{mpCases.length} 条</span>}>
        {mpCases.length === 0 ? (
          <Empty text="暂无小程序用例：挖掘时如检测到小程序工程会自动生成草稿" />
        ) : (
          <Table
            cols={["ID", "标题", "优先级", "状态", "最近运行"]}
            rows={mpCases.map((c) => [
              <span key="id" className="font-mono text-[11px]">{c.id}</span>,
              <span className="block max-w-[360px] truncate" title={c.title}>{c.title}</span>,
              <Tag key="p" t={c.priority} dot={false} />,
              <Tag key="s" t={c.status} dot={false} />,
              c.lastRun ? <Tag key="r" t={c.lastRun.verdict} dot={false} /> : <span key="r" className="text-[10px] text-ink-300">未运行</span>,
            ])}
            actions={(i) => (
              <Btn v="secondary" size="sm" loading={busy === mpCases[i].id}
                onClick={() => void run(mpCases[i])}>执行</Btn>
            )}
          />
        )}
        {Object.entries(hints).map(([cid, list]) => (
          <div key={cid} className="mt-2 rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-2 text-[10px] leading-4 text-amber-800">
            <div className="font-medium">{cid} 执行环境未就绪：</div>
            {list.map((h, i) => <div key={i}>· {h}</div>)}
          </div>
        ))}
      </Card>
    </div>
  );
}
