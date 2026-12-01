import { useEffect, useState } from "react";
import { reposApi, securityApi, tasksApi } from "@/api";
import type { Repo, SecurityFinding, SecurityScan } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Select, Stat, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

type TagColor = "red" | "amber" | "gray" | "green" | "blue";
const SEV: Record<string, TagColor> = { high: "red", medium: "amber", low: "gray" };
const TEST_LABEL: Record<string, string> = { direct: "有测试", indirect: "间接有测试", none: "没有测试" };

/**
 * 安全扫描（对照代码分析手册第 5 章）：
 * 内置规则 + 接口可达/测试标记 + 三维优先级（高危 + 可触达 + 无测试）。
 * 依赖漏洞未启用（需公开漏洞库），页面明确标注，不显示 0 冒充安全。
 */
export function TraceSecurity() {
  const { toast, setDockOpen } = useApp();
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const readyRepos = repos.filter((r) => r.status === "已就绪");
  const [repoId, setRepoId] = useState("");
  const [busy, setBusy] = useState(false);
  const [filter, setFilter] = useState<"all" | "critical" | "secret" | "insecure">("all");
  const [detail, setDetail] = useState<SecurityFinding | null>(null);
  const [scan, setScan] = useState<SecurityScan | null>(null);

  useEffect(() => {
    if (!repoId && readyRepos.length > 0) setRepoId(readyRepos[0].id);
  }, [readyRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const reload = async (targetRepo = repoId) => {
    if (!targetRepo) { setScan(null); return; }
    const doc = await securityApi.latest(targetRepo);
    setScan(doc.ready ? doc : null);
  };

  useEffect(() => { void reload(); }, [repoId]); // eslint-disable-line react-hooks/exhaustive-deps

  const runScan = async () => {
    if (!repoId) { toast("请选择已就绪的仓库"); return; }
    setBusy(true);
    setDockOpen(true);
    try {
      const task = await securityApi.scan(repoId);
      const final = await tasksApi.waitDone(task.id);
      if (final.status === "已完成") {
        toast(`扫描完成：${final.result ?? ""}`);
        await reload();
      } else {
        toast(`扫描未完成：${final.result ?? final.status}`);
      }
    } catch (err) {
      toast(err instanceof Error ? err.message : "扫描失败");
    } finally {
      setBusy(false);
    }
  };

  const ignore = async (finding: SecurityFinding) => {
    if (!scan) return;
    const reason = window.prompt("标为误报的原因（可留空）") ?? "";
    const updated = await securityApi.ignore(scan.id, finding.fingerprint, reason);
    setScan(updated);
    setDetail(null);
    toast("已标为误报：之后的扫描不再提示");
  };

  const toDefect = async (finding: SecurityFinding) => {
    if (!scan) return;
    const draft = await securityApi.toDefect(scan.id, finding.fingerprint);
    toast(`已生成缺陷草稿 ${draft.id}（待确认），请到「任务与报告 → 缺陷管理」确认`);
  };

  const findings = (scan?.findings ?? []).filter((f) => {
    if (filter === "critical") return f.critical;
    if (filter === "secret") return f.category === "密钥泄露";
    if (filter === "insecure") return f.category === "不安全写法";
    return true;
  });

  return (
    <div className="space-y-4">
      <Card title="安全扫描" extra={<span className="text-[10px] text-ink-400">只读源码文本，不执行仓库代码；规则命中为线索，需人工确认</span>}>
        <div className="flex items-end gap-2">
          <Select className="w-64" opts={readyRepos.map((r) => r.system || r.name)}
            value={readyRepos.find((r) => r.id === repoId)?.system || ""}
            onChange={(e) => setRepoId(readyRepos.find((r) => (r.system || r.name) === e.target.value)?.id ?? "")} />
          <Btn v="primary" disabled={busy || !repoId} onClick={() => void runScan()}>
            {busy ? "扫描中…" : scan ? "重新扫描" : "开始扫描"}
          </Btn>
          {scan && <span className="text-[11px] text-ink-500">扫描于 {scan.generatedAt} · {scan.repoName}</span>}
        </div>
        {readyRepos.length === 0 && <div className="mt-2 text-[11px] text-ink-400">没有已就绪的仓库：请先在「仓库接入」完成克隆。</div>}
      </Card>

      {scan && (
        <>
          <div className="grid grid-cols-4 gap-4">
            <Stat label="最要紧（高危+可达+无测试）" value={scan.stats.critical} />
            <Stat label="高危" value={scan.stats.bySeverity.high ?? 0} />
            <Stat label="接口能触达" value={scan.stats.reachable} />
            <Stat label="没有测试" value={scan.stats.untested} />
          </div>

          <Card title={`问题清单（${findings.length}）`} extra={
            <div className="flex items-center gap-2 text-[11px]">
              <span className="text-ink-400">已忽略 {scan.ignoredCount}</span>
              <Btn v={filter === "all" ? "primary" : "ghost"} size="sm" onClick={() => setFilter("all")}>全部</Btn>
              <Btn v={filter === "critical" ? "primary" : "ghost"} size="sm" onClick={() => setFilter("critical")}>最要紧</Btn>
              <Btn v={filter === "secret" ? "primary" : "ghost"} size="sm" onClick={() => setFilter("secret")}>密钥</Btn>
              <Btn v={filter === "insecure" ? "primary" : "ghost"} size="sm" onClick={() => setFilter("insecure")}>不安全写法</Btn>
            </div>
          }>
            <Table
              cols={["严重度", "问题", "位置", "接口可达", "测试", "操作"]}
              rows={findings.map((f) => [
                <Tag key="s" t={f.severity} c={SEV[f.severity]} dot={false} />,
                <span key="t" className="flex items-center gap-1">{f.title}{f.critical && <Tag t="最要紧" c="red" dot={false} />}</span>,
                <span key="p" className="font-mono text-[10px]">{f.file}:{f.line}</span>,
                <Tag key="r" t={f.reachable ? "能" : "不能"} c={f.reachable ? "amber" : "gray"} dot={false} />,
                <Tag key="ts" t={TEST_LABEL[f.testStatus]} c={f.testStatus === "none" ? "red" : "green"} dot={false} />,
                <Btn key="d" v="ghost" onClick={() => setDetail(f)}>详情</Btn>,
              ])}
            />
            {findings.length === 0 && (
              <div className="px-2 py-6 text-center text-xs text-ink-400">
                {scan.findings.length === 0 ? "本次扫描未发现问题（注意：只认已知写法，不等于安全）" : "当前筛选下没有问题"}
              </div>
            )}
          </Card>

          <div className="rounded-lg border border-ink-100 p-3">
            <div className="mb-1.5 text-xs font-medium">扫描工具</div>
            <div className="flex flex-wrap gap-1.5">
              {(scan.stats.tools ?? []).map((tool) => (
                <Tag key={tool.id}
                  t={`${tool.id}${tool.available ? ` · ${tool.count}` : " · 未安装"}`}
                  c={tool.available ? "green" : "gray"} dot={false} />
              ))}
              <Tag t={`内置规则 · ${scan.stats.byTool?.builtin ?? 0}`} c="blue" dot={false} />
            </div>
            {(scan.stats.tools ?? []).filter((t) => t.available && t.error).map((t) => (
              <div key={t.id} className="mt-1 text-[10px] text-rose-600">{t.id} 运行异常：{t.error}</div>
            ))}
            <div className="mt-1 text-[10px] text-ink-400">
              未安装的工具不参与扫描；bandit 通过平台虚拟环境运行，gitleaks/opengrep 需在服务器安装。
            </div>
          </div>

          <div className="rounded-lg bg-ink-50 p-3 text-[11px] text-ink-500">
            <div className="mb-1 font-medium text-ink-600">扫描范围与边界</div>
            <ul className="list-disc pl-4 space-y-0.5">
              <li>{scan.stats.note}</li>
              <li>{scan.stats.dependencies}</li>
              <li>密钥内容不会展示完整值：命中行按源码原样显示，请勿在截图中传播真实凭据。</li>
            </ul>
          </div>
        </>
      )}

      <DetailDrawer
        open={!!detail}
        title={detail ? `安全问题 · ${detail.ruleId}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "问题", value: detail.title },
          { label: "严重度", value: <Tag t={detail.severity} c={SEV[detail.severity]} dot={false} /> },
          { label: "位置", value: <span className="font-mono text-[11px]">{detail.file}:{detail.line}</span> },
          { label: "所在方法", value: detail.method || "—" },
          { label: "接口可达", value: detail.reachable ? "能（存在从接口到这里的调用路径）" : "不能（外部请求触发不到，动态调用除外）" },
          { label: "测试", value: TEST_LABEL[detail.testStatus] },
          { label: "工具", value: `${detail.tool ?? "builtin"}${(detail.alsoReportedBy ?? []).length ? `（其他扫描器也报了：${detail.alsoReportedBy!.join("、")}）` : ""}` },
        ] : []}
        footer={detail ? (
          <>
            <Btn v="ghost" onClick={() => void ignore(detail)}>标为误报</Btn>
            <Btn onClick={() => void toDefect(detail)}>转成缺陷草稿</Btn>
          </>
        ) : undefined}
      >
        {detail && (
          <div className="space-y-3">
            <pre className="overflow-x-auto rounded bg-slate-900 p-3 text-[11px] text-emerald-300 whitespace-pre-wrap">{detail.snippet}</pre>
            <div className="text-xs text-ink-600"><span className="text-ink-500">建议：</span>{detail.advice}</div>
            <div className="text-[10px] text-ink-400">
              标为误报后，同一处代码在后续扫描中不再提示（按「规则+路径+命中内容」指纹去重）。
              转成缺陷走草稿两阶段：人工确认后才成为正式缺陷。
            </div>
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}