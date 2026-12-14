import { useEffect, useState } from "react";
import { coverageApi, reposApi, tasksApi } from "@/api";
import type { CoverageEndpoint, CoverageOverview, CoverageRun, CoverageTarget } from "@/api/types";
import type { CoverageTargetInput } from "@/api/coverage";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Modal } from "@/components/ui";
import { CoverageStats } from "./api/coverage/CoverageStats";
import { CoverageRuntimeCard } from "./api/coverage/CoverageRuntimeCard";
import { CoverageTargetsCard } from "./api/coverage/CoverageTargetsCard";
import { CoverageTargetModal } from "./api/coverage/CoverageTargetModal";
import { CoverageRunsTable } from "./api/coverage/CoverageRunsTable";
import { EndpointCoverageTable } from "./api/coverage/EndpointCoverageTable";
import { CoverageRunModal, type CoverageRunOptions } from "./api/coverage/CoverageRunModal";
import { ApiWorkspaceDrawer } from "./api/ApiWorkspaceDrawer";
import { confirmDelete } from "@/lib/confirm";

const EMPTY: CoverageOverview = {
  docker: { available: false, version: "", error: "" }, targets: [], baseline: null,
  latestRun: null, runs: [], endpoints: [],
};

function toInput(target: CoverageTarget, enabled = target.enabled): CoverageTargetInput {
  return {
    name: target.name, service: target.service, repoId: target.repoId, language: target.language,
    dockerfile: target.dockerfile, context: target.context, startCommand: [...target.startCommand],
    containerPort: target.containerPort, healthPath: target.healthPath,
    readyTimeoutSeconds: target.readyTimeoutSeconds, buildTimeoutSeconds: target.buildTimeoutSeconds,
    sourceRoot: target.sourceRoot, classFilesPath: target.classFilesPath,
    env: target.env.map((item) => ({ key: item.key, value: item.value, secret: item.secret })),
    dataDependencies: target.dataDependencies.map((item) => ({ ...item })), enabled,
  };
}

/** API 测试 → 代码覆盖率：隔离服务、基线、运行与接口链路。 */
export function ApiCoverage() {
  const { data, reload } = useAsync(() => coverageApi.overview(), [], EMPTY);
  const { data: repos } = useAsync(() => reposApi.list().catch(() => []), [], []);
  const { toast, setDockOpen } = useApp();
  const [selected, setSelected] = useState("");
  const [modal, setModal] = useState(false);
  const [editing, setEditing] = useState<CoverageTarget | null>(null);
  const [runModal, setRunModal] = useState<"full" | "">("");
  const [busy, setBusy] = useState(false);
  const [inspect, setInspect] = useState<{ runId: string; endpoint: CoverageEndpoint } | null>(null);
  const [logRun, setLogRun] = useState<CoverageRun | null>(null);
  const [logs, setLogs] = useState<{ build: string; service: string; error: string } | null>(null);
  const enabled = data.targets.filter((item) => item.enabled);

  useEffect(() => {
    if (selected && enabled.some((item) => item.id === selected)) return;
    setSelected(enabled[0]?.id ?? "");
  }, [data.targets, selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (input: CoverageTargetInput) => {
    try {
      if (editing) await coverageApi.updateTarget(editing.id, input);
      else await coverageApi.createTarget(input);
      toast(editing ? "隔离服务已更新" : "隔离服务已创建");
      setModal(false);
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };
  const toggle = async (target: CoverageTarget) => {
    try {
      await coverageApi.updateTarget(target.id, toInput(target, !target.enabled));
      toast(target.enabled ? "已停用" : "已启用");
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "更新失败");
    }
  };
  const check = async (target: CoverageTarget) => {
    try {
      const result = await coverageApi.checkTarget(target.id);
      toast(result.ok ? "预检通过" : `预检未通过：${result.problems.join("；")}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "预检失败");
    }
  };
  const remove = async (target: CoverageTarget) => {
    if (!confirmDelete(target.name)) return;
    try {
      await coverageApi.deleteTarget(target.id);
      toast("已删除隔离服务");
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除失败");
    }
  };
  const run = async (options: CoverageRunOptions) => {
    setRunModal("");
    setBusy(true);
    setDockOpen(true);
    try {
      const task = await coverageApi.start({ ...options, scope: "full" });
      const final = await tasksApi.waitDone(task.id);
      toast(final.status === "已完成" ? `覆盖率运行完成：${final.result ?? ""}` : `覆盖率运行未完成：${final.result ?? final.status}`);
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "运行失败");
    } finally {
      setBusy(false);
    }
  };
  const openLogs = async (runItem: CoverageRun) => {
    setLogRun(runItem);
    setLogs(null);
    try {
      setLogs(await coverageApi.logs(runItem.id));
    } catch (e) {
      toast(e instanceof Error ? e.message : "日志加载失败");
    }
  };
  const latest = data.latestRun;
  return (
    <div className="space-y-4">
      <CoverageStats baseline={data.baseline} latestRun={latest} docker={data.docker} />
      <CoverageRuntimeCard docker={data.docker} targets={data.targets} selected={selected} busy={busy}
        onSelect={setSelected} onRun={() => setRunModal("full")} onRefresh={reload} />
      <CoverageTargetsCard targets={data.targets} busy={busy} onCreate={() => { setEditing(null); setModal(true); }}
        onEdit={(target) => { setEditing(target); setModal(true); }} onToggle={(target) => void toggle(target)}
        onCheck={(target) => void check(target)} onDelete={(target) => void remove(target)} />
      <CoverageRunsTable runs={data.runs} onLogs={(item) => void openLogs(item)} />
      <EndpointCoverageTable endpoints={data.endpoints}
        onChain={(endpoint) => latest && setInspect({ runId: latest.id, endpoint })} />
      {inspect && (
        <ApiWorkspaceDrawer open={!!inspect} apiId={inspect.endpoint.apiId}
          method={inspect.endpoint.method} path={inspect.endpoint.path}
          initialTab="coverage" onClose={() => setInspect(null)} onChanged={reload} />
      )}
      <CoverageTargetModal open={modal} target={editing} repos={repos} onClose={() => setModal(false)} onSave={save} />
      <CoverageRunModal open={!!runModal} targets={data.targets} scope="full" onClose={() => setRunModal("")} onStart={(options) => void run(options)} />
      <Modal open={!!logRun} title={`运行日志 · ${logRun?.id ?? ""}`} onClose={() => setLogRun(null)} width="max-w-3xl"
        footer={<Btn v="ghost" onClick={() => { setLogRun(null); setLogs(null); }}>关闭</Btn>}>
        <div className="space-y-3 text-[11px]">
          <div><div className="mb-1 font-medium text-ink-700">错误</div><pre className="max-h-32 overflow-auto rounded bg-rose-50 p-2 text-rose-700 whitespace-pre-wrap">{logRun?.error || "无"}</pre></div>
          <div><div className="mb-1 font-medium text-ink-700">构建日志</div><pre className="max-h-48 overflow-auto rounded bg-slate-950 p-2 text-slate-300 whitespace-pre-wrap">{logs?.build || logRun?.build?.logTail || "无"}</pre></div>
          <div><div className="mb-1 font-medium text-ink-700">服务日志</div><pre className="max-h-48 overflow-auto rounded bg-slate-950 p-2 text-slate-300 whitespace-pre-wrap">{logs?.service || logRun?.runtime?.serviceLogTail || "无"}</pre></div>
        </div>
      </Modal>
    </div>
  );
}
