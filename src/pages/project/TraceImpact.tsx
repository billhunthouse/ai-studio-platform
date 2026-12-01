import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { impactApi, reposApi } from "@/api";
import type { ImpactResult, ImpactRun, ImpactSnapshot, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Stat, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { ImpactCodeLinkedNote, ImpactLinkageSections, ImpactUntestedMethods } from "./impact/ImpactSections";

const RISK_COLOR: Record<string, "green" | "gray" | "amber" | "red"> = {
  none: "gray", low: "green", medium: "amber", high: "red",
};
const RISK_LABEL: Record<string, string> = { none: "无影响", low: "低", medium: "中", high: "高" };

/** 变更影响分析（地基四 P0）：变更文件 → 受影响接口 → 应重跑用例。 */
export function TraceImpact() {
  const { toast, setDockOpen, projectId, projects } = useApp();
  const { data: snapshots, reload: reloadSnapshots } = useAsync(() => impactApi.snapshots(), [], [] as ImpactSnapshot[]);
  const { data: runs, reload: reloadRuns } = useAsync(() => impactApi.runs(), [], [] as ImpactRun[]);
  const [params] = useSearchParams();
  const initialMode = params.get("mode");
  const [mode, setMode] = useState<"snapshot" | "git" | "function">(
    initialMode === "function" || initialMode === "git" ? initialMode : "snapshot");
  const [methodId, setMethodId] = useState(params.get("methodId") ?? "");
  const [repo, setRepo] = useState("");
  const [repoId, setRepoId] = useState(params.get("repoId") ?? "");
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const readyRepos = repos.filter((r) => r.status === "已就绪");
  const [snapshotId, setSnapshotId] = useState("");
  const [baseRef, setBaseRef] = useState("");
  const [headRef, setHeadRef] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<ImpactResult | null>(null);
  // 项目绑定的本地仓库路径（仓库接入克隆后自动写入）→ 自动带出
  const boundRepoPath = projects.find((p) => p.id === projectId)?.repoPath ?? "";
  // 有已登记仓库时优先按仓库分析（服务端解析路径）；否则兼容手填目录
  useEffect(() => {
    if (readyRepos.length > 0 && !repoId) setRepoId(readyRepos[0].id);
  }, [readyRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (boundRepoPath && !repo && !repoId) setRepo(boundRepoPath);
  }, [boundRepoPath]); // eslint-disable-line react-hooks/exhaustive-deps

  const capture = async () => {
    if (!repo.trim()) { toast("请填写仓库绝对路径"); return; }
    setBusy(true);
    try {
      const snap = await impactApi.captureSnapshot(repo.trim(), `基线 ${new Date().toLocaleTimeString("zh-CN", { hour12: false })}`);
      setSnapshotId(snap.id);
      reloadSnapshots();
      toast(`已采集基线快照 ${snap.id}（${snap.fileCount} 个源码文件）`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "采集失败");
    } finally {
      setBusy(false);
    }
  };

  const analyze = async () => {
    if (mode === "function") {
      if (!repoId || !methodId.trim()) { toast("「按一个函数」需要选择仓库并指定方法"); return; }
    } else if (!repoId && !repo.trim()) {
      toast("请选择仓库或填写目录绝对路径"); return;
    }
    if (mode === "snapshot" && !snapshotId) { toast("请先选择或采集基线快照"); return; }
    setBusy(true);
    try {
      const res = await impactApi.analyze({
        mode,
        methodId: mode === "function" ? methodId.trim() : undefined,
        repoId: repoId || undefined,
        repo: repoId ? undefined : repo.trim(),
        snapshotId: mode === "snapshot" ? snapshotId : undefined,
        baseRef: mode === "git" ? baseRef.trim() : undefined,
        headRef: mode === "git" ? headRef.trim() : undefined,
      });
      setResult(res);
      reloadRuns();
      toast(`分析完成：受影响接口 ${res.affectedApis.length + res.uncoveredApis.length} 个，推荐回归 ${res.recommendedCases.length} 条`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "分析失败");
      setDockOpen(false);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="变更影响分析" extra={<span className="text-[10px] text-ink-400">静态分析：结论为回归范围线索，不直接作为门禁阻断</span>}>
        <div className="grid grid-cols-4 gap-3">
          <Field label="变更来源">
            <Select className="w-full" opts={["快照对比", "git 提交对比", "按一个函数"]}
              value={mode === "snapshot" ? "快照对比" : mode === "git" ? "git 提交对比" : "按一个函数"}
              onChange={(e) => setMode(e.target.value === "快照对比" ? "snapshot" : e.target.value === "git 提交对比" ? "git" : "function")} />
          </Field>
          {readyRepos.length > 0 ? (
            <Field label="被分析仓库（多仓库项目按角色区分）">
              <Select className="w-full"
                opts={["", ...readyRepos.map((r) => `${r.system || r.name} · ${r.role === "frontend" ? "前端" : r.role === "backend" ? "后端" : "其他"}`)]}
                value={repoId ? `${readyRepos.find((r) => r.id === repoId)?.system || readyRepos.find((r) => r.id === repoId)?.name} · ${readyRepos.find((r) => r.id === repoId)?.role === "frontend" ? "前端" : "后端"}` : ""}
                onChange={(e) => {
                  const label = e.target.value;
                  const picked = readyRepos.find((r) => `${r.system || r.name} · ${r.role === "frontend" ? "前端" : r.role === "backend" ? "后端" : "其他"}` === label);
                  setRepoId(picked?.id ?? "");
                }} />
              <div className="mt-1 text-[10px] text-ink-400">
                仓库来自「仓库接入」；选择后自动使用其本地克隆目录。结果会附带跨系统调用方与前端调用点。
              </div>
            </Field>
          ) : (
            <Field label={boundRepoPath ? "仓库/目录（来自项目绑定）" : "仓库/目录（绝对路径）"}>
              <Input className="w-full" value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="/Users/me/project/backend" />
              {boundRepoPath && repo === boundRepoPath && (
                <div className="mt-1 text-[10px] text-ink-400">
                  已自动带出项目绑定路径；如需分析其他目录可直接修改。绑定路径可在「仓库接入」或项目编辑中调整。
                </div>
              )}
            </Field>
          )}
          {mode === "snapshot" ? (
            <>
              <Field label="基线快照">
                <Select className="w-full" opts={["", ...snapshots.map((s) => `${s.id} · ${s.label}`)]}
                  value={snapshots.find((s) => s.id === snapshotId) ? `${snapshotId} · ${snapshots.find((s) => s.id === snapshotId)!.label}` : ""}
                  onChange={(e) => setSnapshotId(e.target.value.split(" · ")[0])} />
              </Field>
              <div className="flex items-end">
                <Btn v="secondary" disabled={busy} onClick={() => void capture()}>采集当前为基线</Btn>
              </div>
            </>
          ) : mode === "git" ? (
            <>
              <Field label="基准（base）"><Input className="w-full" value={baseRef} onChange={(e) => setBaseRef(e.target.value)} placeholder="例如 v1.2 或 HEAD~1" /></Field>
              <Field label="对比目标（head，可空=工作区）"><Input className="w-full" value={headRef} onChange={(e) => setHeadRef(e.target.value)} /></Field>
            </>
          ) : (
            <>
              <Field label="方法（Class#method）">
                <Input className="w-full font-mono" value={methodId} onChange={(e) => setMethodId(e.target.value)}
                  placeholder="例如 OrderService#createOrder" />
              </Field>
              <div className="flex items-end text-[10px] text-ink-400">
                不需要 git 历史：假设修改该方法，按调用关系推算受影响的接口与调用方（来源可选「调用链 → 符号详情」）。
              </div>
            </>
          )}
        </div>
        <div className="mt-3 flex items-center gap-2">
          <Btn v="primary" disabled={busy} onClick={() => void analyze()}>{busy ? "分析中…" : "分析变更影响"}</Btn>
          {mode === "snapshot" && (
            <span className="text-[10px] text-ink-400">
              适用于没有 git 历史的仓库：先采集基线 → 开发改动后再次分析，平台对比文件哈希得出变更集。
            </span>
          )}
        </div>
      </Card>

      {result && (
        <>
          <div className="grid grid-cols-4 gap-4">
            <Stat label="变更文件" value={result.changedTotal} />
            <Stat label="受影响接口" value={result.affectedApis.length + result.uncoveredApis.length} />
            <Stat label="推荐回归用例" value={result.recommendedCases.length} />
            <Stat label="风险等级" value={RISK_LABEL[result.risk.level]} />
          </div>

          <Card title={`分析结果 · ${result.runId}（${result.label}${result.analyzedRepo ? ` · ${result.analyzedRepo.system || result.analyzedRepo.name}` : ""}）`}
            extra={<div className="flex items-center gap-2">
              {result.methodLevel && <Tag t="方法级" c="blue" dot={false} />}
              <Tag t={`风险 ${RISK_LABEL[result.risk.level]}`} c={RISK_COLOR[result.risk.level]} dot={false} />
            </div>}>
            <div className="mb-3 flex flex-wrap gap-1.5">
              {result.risk.reasons.map((r) => <Tag key={r} t={r} c="gray" dot={false} />)}
            </div>
            {result.methodLevelNote && (
              <div className="mb-3 rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-600">{result.methodLevelNote}</div>
            )}
            {(result.changedMethods ?? []).length > 0 && (
              <div className="mb-4">
                <div className="mb-1.5 text-xs font-medium">变更方法（{result.changedMethods!.length}）</div>
                <div className="flex flex-wrap gap-1.5">
                  {result.changedMethods!.map((m) => (
                    <Tag key={m.id} t={`${m.id}${m.change === "deleted" ? "（已删除）" : ""}`}
                      c={m.change === "deleted" ? "gray" : "blue"} dot={false} />
                  ))}
                </div>
              </div>
            )}

            <div className="mb-4">
              <div className="mb-1.5 text-xs font-medium">应重跑用例（{result.recommendedCases.length}）</div>
              <Table
                cols={["用例", "标题", "关联接口", "入选理由"]}
                rows={result.recommendedCases.map((c) => [c.caseId, c.title, c.relatedApi, c.reason])}
              />
              {result.recommendedCases.length === 0 && (
                <div className="px-2 py-3 text-xs text-ink-400">没有可重跑的关联用例：受影响接口均未被用例覆盖，需人工确认回归范围。</div>
              )}
            </div>

            <ImpactCodeLinkedNote result={result} />
            <ImpactUntestedMethods result={result} />
            <ImpactLinkageSections result={result} />

            <div className="mb-4">
              <div className="mb-1.5 text-xs font-medium">有测试覆盖的受影响接口（{result.affectedApis.length}）</div>
              <Table
                cols={["接口", "摘要", "入口", "命中文件", "方法级路径"]}
                rows={result.affectedApis.map((a) => [
                  `${a.method} ${a.path}`, a.summary, a.entryPoint || "—", a.files.join("、"),
                  (a.methods ?? []).length
                    ? `${a.methods!.map((m) => m.method).join("、")}（${a.methods![0].depth} 层）`
                    : "—",
                ])}
              />
            </div>

            {result.uncoveredApis.length > 0 && (
              <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
                <div className="mb-1.5 text-xs font-medium text-amber-700">
                  未覆盖的受影响接口（{result.uncoveredApis.length}）——建议补用例，不计入回归推荐
                </div>
                <Table
                  cols={["接口", "摘要", "入口", "方法级路径"]}
                  rows={result.uncoveredApis.map((a) => [
                    `${a.method} ${a.path}`, a.summary, a.entryPoint || "—",
                    (a.methods ?? []).length ? a.methods!.map((m) => m.method).join("、") : "—",
                  ])}
                />
              </div>
            )}

            {result.unmatchedFiles.length > 0 && (
              <div className="mb-4">
                <div className="mb-1.5 text-xs font-medium">未匹配到代码产物的变更文件（{result.unmatchedFiles.length}）</div>
                <pre className="max-h-40 overflow-auto rounded bg-ink-50 p-2 text-[11px] text-ink-600">{result.unmatchedFiles.join("\n")}</pre>
              </div>
            )}

            <div className="rounded-lg bg-ink-50 p-3 text-[11px] text-ink-500">
              <div className="mb-1 font-medium text-ink-600">分析边界（必读）</div>
              <ul className="list-disc pl-4 space-y-0.5">
                {result.boundaries.map((b) => <li key={b}>{b}</li>)}
              </ul>
            </div>
          </Card>
        </>
      )}

      <div className="grid grid-cols-2 gap-4">
        <Card title="基线快照">
          <Table
            cols={["ID", "标签", "文件数", "采集时间", ""]}
            rows={snapshots.map((s) => [
              s.id, s.label, `${s.fileCount}${s.truncated ? "+" : ""}`, s.createdAt,
              <Btn key="d" v="danger" onClick={() => { void impactApi.removeSnapshot(s.id).then(() => { reloadSnapshots(); toast("快照已删除"); }); }}>删除</Btn>,
            ])}
          />
          {snapshots.length === 0 && <div className="px-2 py-4 text-xs text-ink-400">暂无快照：无 git 历史的仓库请先采集基线。</div>}
        </Card>

        <Card title="分析历史">
          <Table
            cols={["ID", "模式", "变更/接口/用例", "风险", "时间"]}
            rows={runs.map((r) => [
              r.id,
              r.mode === "git" ? "git 提交" : r.mode === "function" ? "按函数" : "快照对比",
              `${r.summary.changedTotal} / ${r.summary.affectedApis} / ${r.summary.recommendedCases}`,
              <Tag key="r" t={RISK_LABEL[r.summary.risk] ?? r.summary.risk} c={RISK_COLOR[r.summary.risk] ?? "gray"} dot={false} />,
              r.generatedAt,
            ])}
          />
          {runs.length === 0 && <div className="px-2 py-4 text-xs text-ink-400">暂无分析记录</div>}
        </Card>
      </div>
    </div>
  );
}