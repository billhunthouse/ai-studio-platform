import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { impactApi, reposApi } from "@/api";
import type { ImpactResult, ImpactRun, ImpactSnapshot, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Stat, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { ImpactResultCard, RISK_COLOR, RISK_LABEL } from "./impact/ImpactResultCard";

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
    if (readyRepos.length > 0 && !repoId) {
      // 变更影响的主场景是后端代码变更：默认优先后端仓库，前端仓库按需手选
      const backend = readyRepos.find((r) => r.role === "backend");
      setRepoId((backend ?? readyRepos[0]).id);
    }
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
      const res = await impactApi.radar({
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
      toast(`雷达报告已生成：受影响接口 ${res.affectedApis.length + res.uncoveredApis.length} 个，推荐回归 ${res.recommendedCases.length} 条`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "分析失败");
      setDockOpen(false);
    } finally {
      setBusy(false);
    }
  };

  /** 历史记录回看：全量 run 直接复用结果区；存量摘要-only 记录提示重新分析 */
  const viewRun = async (runId: string) => {
    setBusy(true);
    try {
      const run = await impactApi.run(runId);
      if (!run.full || !run.result) {
        toast("该记录为历史摘要（未存全量结果），请重新分析生成雷达报告");
        return;
      }
      setResult({ ...run.result, runId: run.id });
      toast(`已载入 ${run.id} 的分析结果`);
    } catch (err) {
      toast(err instanceof Error ? err.message : "读取失败");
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
          <Btn v="primary" disabled={busy} onClick={() => void analyze()}>{busy ? "分析中…" : "分析并生成雷达报告"}</Btn>
          {mode === "snapshot" && (
            <span className="text-[10px] text-ink-400">
              适用于没有 git 历史的仓库：先采集基线 → 开发改动后再次分析，平台对比文件哈希得出变更集。
            </span>
          )}
        </div>
      </Card>

      {result && <ImpactResultCard result={result} />}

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
            cols={["ID", "模式", "变更/接口/用例", "风险", "时间", ""]}
            rows={runs.map((r) => [
              r.id,
              r.mode === "git" ? "git 提交" : r.mode === "function" ? "按函数" : "快照对比",
              `${r.summary.changedTotal} / ${r.summary.affectedApis} / ${r.summary.recommendedCases}`,
              <Tag key="r" t={RISK_LABEL[r.summary.risk] ?? r.summary.risk} c={RISK_COLOR[r.summary.risk] ?? "gray"} dot={false} />,
              r.generatedAt,
              <Btn key="v" v="secondary" size="sm" disabled={busy} onClick={() => void viewRun(r.id)}>查看</Btn>,
            ])}
          />
          {runs.length === 0 && <div className="px-2 py-4 text-xs text-ink-400">暂无分析记录</div>}
        </Card>
      </div>
    </div>
  );
}