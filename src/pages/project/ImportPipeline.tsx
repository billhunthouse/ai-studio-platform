import { useState } from "react";
import { pipelineApi } from "@/api/pipeline";
import type { Pipeline, PipelineNode, PipelineNodeKey } from "@/api/pipeline";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Modal, Select, Stat, Tag } from "@/components/ui";

/** 五个节点（顺序即 DAG 拓扑） */
const NODE_ORDER: PipelineNodeKey[] = ["clone", "detect", "mine", "cases", "review"];

const NODE_COLOR: Record<string, "gray" | "blue" | "green" | "amber" | "red"> = {
  pending: "gray",
  running: "blue",
  ok: "green",
  skipped: "gray",
  failed: "red",
};

const NODE_LABEL: Record<string, string> = {
  pending: "待执行",
  running: "执行中",
  ok: "完成",
  skipped: "跳过",
  failed: "失败",
};

const NODE_DESC: Record<PipelineNodeKey, string> = {
  clone: "克隆 GitHub 仓库到平台托管目录",
  detect: "探测工程类型（backend/web/h5/mp/app）",
  mine: "挖掘需求（模块→主需求、功能点→子需求）",
  cases: "按平台矩阵生成测试用例草稿",
  review: "需求质量评估（4 个 Skill 维度打分）",
};

/** 导入流水线：GitHub 地址一键走完 克隆→探测→挖掘需求→生成用例→需求评估。 */
export function ImportPipeline() {
  const { toast, setDockOpen } = useApp();
  const { data: pipelines, reload } = useAsync(() => pipelineApi.list(), [], [] as Pipeline[]);
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({
    repoUrl: "",
    repoName: "",
    branch: "main",
    role: "other",
    system: "",
    enabled: NODE_ORDER as PipelineNodeKey[],
  });
  const [busyId, setBusyId] = useState<string | null>(null);

  const toggleNode = (key: PipelineNodeKey) => {
    setForm((f) => ({
      ...f,
      enabled: f.enabled.includes(key)
        ? f.enabled.filter((k) => k !== key)
        : [...f.enabled, key],
    }));
  };

  const create = async () => {
    if (!form.repoUrl.trim()) {
      toast("请填写 GitHub 仓库地址");
      return;
    }
    const repoName = form.repoName.trim() || form.repoUrl.trim().split("/").pop()?.replace(/\.git$/, "") || "";
    setBusyId("__create__");
    setDockOpen(true);
    try {
      await pipelineApi.create({
        repoUrl: form.repoUrl.trim(),
        repoName,
        branch: form.branch.trim() || "main",
        role: form.role,
        system: form.system.trim(),
        enabled: form.enabled,
      });
      setOpen(false);
      setForm((f) => ({ ...f, repoUrl: "", repoName: "", system: "" }));
      reload();
      toast("导入流水线已启动，进度见全局任务悬浮窗");
    } catch (err) {
      toast(err instanceof Error ? err.message : "启动失败");
    } finally {
      setBusyId(null);
    }
  };

  const resume = async (p: Pipeline) => {
    setBusyId(p.id);
    setDockOpen(true);
    try {
      const r = await pipelineApi.resume(p.id);
      toast(`已从节点「${r.resumeFrom}」重跑`);
      reload();
    } catch (err) {
      toast(err instanceof Error ? err.message : "重跑失败");
    } finally {
      setBusyId(null);
    }
  };

  const nodeTag = (node: PipelineNode) => (
    <span key={node.key} className="flex flex-col items-center gap-1" title={NODE_DESC[node.key]}>
      <Tag t={node.name} c={NODE_COLOR[node.status] ?? "gray"} dot={false} />
      <span className="text-[10px] text-ink-400">{NODE_LABEL[node.status] ?? node.status}</span>
    </span>
  );

  const finished = pipelines.filter((p) => p.status === "completed").length;
  const failed = pipelines.filter((p) => p.status === "failed").length;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="流水线总数" value={pipelines.length} />
        <Stat label="已完成" value={finished} />
        <Stat label="失败" value={failed} />
        <Stat label="进行中" value={pipelines.filter((p) => p.status === "running").length} />
      </div>

      <Card
        title="导入流水线"
        extra={<Btn onClick={() => setOpen(true)}>新建导入</Btn>}
      >
        <div className="space-y-3">
          {pipelines.length === 0 && (
            <div className="px-4 py-8 text-center text-xs text-ink-400">
              尚无导入流水线。点击「新建导入」，填入 GitHub 地址即可一键走完
              克隆 → 探测 → 挖掘需求 → 生成用例 → 需求质量评估。
            </div>
          )}

          {pipelines.map((p) => (
            <div key={p.id} className="rounded-lg border border-line bg-white p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <span className="font-medium text-ink-800">{p.repoName}</span>
                  <span className="font-mono text-[11px] text-ink-400" title={p.repoUrl}>
                    {p.repoUrl.length > 48 ? `${p.repoUrl.slice(0, 48)}…` : p.repoUrl}
                  </span>
                  <Tag t={p.status} c={p.status === "completed" ? "green" : p.status === "failed" ? "red" : p.status === "running" ? "blue" : "gray"} dot={false} />
                </div>
                <div className="flex items-center gap-1 text-[11px] text-ink-400">
                  {p.status === "failed" && (
                    <Btn v="ghost" disabled={busyId === p.id} onClick={() => void resume(p)}>重跑</Btn>
                  )}
                  <span>{p.createdAt}</span>
                </div>
              </div>

              {/* 节点进度条 */}
              <div className="mt-3 flex items-center gap-2">
                {NODE_ORDER.map((key, idx) => (
                  <div key={key} className="flex items-center gap-2">
                    {idx > 0 && <span className="h-px w-4 bg-line" />}
                    {nodeTag(p.nodes[key])}
                  </div>
                ))}
              </div>

              {p.status === "failed" && p.error && (
                <div className="mt-2 rounded-lg border border-rose-100 bg-rose-50/50 p-2 text-[11px] text-rose-600">
                  {p.error}
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="mt-3 rounded-lg bg-ink-50 p-3 text-[11px] text-ink-500">
          <div className="mb-1 font-medium text-ink-600">说明</div>
          <ul className="list-disc pl-4 space-y-0.5">
            <li>五个节点线性依赖，任一节点失败不丢弃上游资产，可「重跑」从失败节点继续</li>
            <li>克隆走平台托管目录；私有仓库需本机已配置好可访问凭证</li>
            <li>需求质量评估依赖 LLM 配置（未配置时降级为 0 分，不阻塞流程）</li>
            <li>全过程在「任务与报告」与全局任务悬浮窗可见</li>
          </ul>
        </div>
      </Card>

      {open && (
        <Modal open={open} title="新建导入流水线" onClose={() => setOpen(false)}
          footer={<><Btn v="ghost" onClick={() => setOpen(false)}>取消</Btn><Btn disabled={busyId === "__create__"} onClick={() => void create()}>启动</Btn></>}>
          <div className="space-y-3">
            <Field label="GitHub 仓库地址">
              <Input className="w-full" value={form.repoUrl} autoFocus
                placeholder="https://github.com/owner/repo.git"
                onChange={(e) => setForm({ ...form, repoUrl: e.target.value })} />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="仓库名称（可选，默认取地址）">
                <Input className="w-full" value={form.repoName} placeholder="learningback"
                  onChange={(e) => setForm({ ...form, repoName: e.target.value })} />
              </Field>
              <Field label="分支">
                <Input className="w-full" value={form.branch}
                  onChange={(e) => setForm({ ...form, branch: e.target.value })} />
              </Field>
              <Field label="角色">
                <Select className="w-full" opts={["backend", "frontend", "other"]} value={form.role}
                  onChange={(e) => setForm({ ...form, role: e.target.value })} />
              </Field>
              <Field label="所属系统（可选）">
                <Input className="w-full" value={form.system}
                  onChange={(e) => setForm({ ...form, system: e.target.value })} />
              </Field>
            </div>

            <Field label="启用节点">
              <div className="flex flex-wrap gap-2">
                {NODE_ORDER.map((key) => (
                  <label key={key} className="flex cursor-pointer items-center gap-1.5 rounded-lg border border-line px-2 py-1 text-xs">
                    <input type="checkbox" checked={form.enabled.includes(key)}
                      onChange={() => toggleNode(key)} />
                    <span>{NODE_DESC[key].split("（")[0]}</span>
                  </label>
                ))}
              </div>
            </Field>
          </div>
        </Modal>
      )}
    </div>
  );
}
