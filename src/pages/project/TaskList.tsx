import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import type { Task } from "@/api/types";
import { useApp, useTasks } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { downloadText } from "@/lib/download";
import { Btn, Card, Progress, Stat, Table, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

/** 任务中心：仅展示当前项目的真实任务与质量运行投影。 */
export function TaskList() {
  const { pauseTask, retryTask, removeTask, clearCompleted, toast, isAdmin, projectRole } = useApp();
  const { pid } = useParams();
  const navigate = useNavigate();
  const tasks = useTasks().filter((task) => task.projectId === pid);
  const canEdit = isAdmin || projectRole === "管理员" || projectRole === "开发者";
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("全部状态");
  const [selectedDetail, setDetail] = useState<Task | null>(null);
  useEffect(() => setDetail(null), [pid]);
  const detail = tasks.find((task) => task.id === selectedDetail?.id) ?? selectedDetail;

  const list = tasks.filter((task) =>
    (status === "全部状态" || task.status === status)
    && (!query || task.name.includes(query) || task.type.includes(query)),
  );

  const retry = (task: Task) => {
    // 仅支持已登记重放执行器的任务类型；其他类型由后端明确返回 409。
    retryTask(task.id);
  };

  const taskAction = (task: Task) => {
    const links: Record<string, { path: string; label: string }> = {
      "repository-profile": { path: "quality/repository", label: "仓库、规则与用例" },
      "repository-design": { path: "quality/repository", label: "仓库、规则与用例" },
      "agent-capability": { path: "quality/capabilities", label: "产物、审核与来源" },
      "model-semantic-evaluation": { path: "quality/model-evaluations", label: "模型评测证据" },
      "retrieval-evaluation": { path: "quality/evaluations", label: "评测结果与证据" },
      "quality-runtime": { path: "quality/runtime", label: "运行、审批与证据" },
    };
    const target = task.kind ? links[task.kind] : undefined;
    if (target) {
      return <Link className="text-sm text-brand-600" to={`/project/${pid}/${target.path}?run=${encodeURIComponent(task.id)}`}>{target.label}</Link>;
    }
    if (task.type === "质量 Skill" && task.id.startsWith("QR-")) {
      return <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/runs?run=${encodeURIComponent(task.id)}`}>质量结果</Link>;
    }
    return (
      <>
        <Btn v="ghost" onClick={() => setDetail(task)}>详情</Btn>
        {task.status === "进行中" ? (
          <Btn v="ghost" disabled={!canEdit || task.runtime?.status === "cancelling"} onClick={() => pauseTask(task.id)}>{task.kind === "knowledge-index" ? "请求取消" : "暂停"}</Btn>
        ) : (
          <Btn v="ghost" disabled={!canEdit} onClick={() => retry(task)}>重试</Btn>
        )}
        {task.kind !== "knowledge-index" && <Btn v="danger" disabled={!canEdit} onClick={() => { if (confirmDelete(task.name)) removeTask(task.id); }}>移除</Btn>}
      </>
    );
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat label="任务总数" value={tasks.length} tip="口径：当前项目真实任务记录总数，按任务表和 Runtime 只读投影实时计数。" />
        <Stat label="进行中" value={tasks.filter((task) => task.status === "进行中").length} tip="口径：当前状态为「进行中」的任务数，包含等待审批或取消中的实际运行。" />
        <Stat label="已完成" value={tasks.filter((task) => task.status === "已完成").length} tip="口径：任务流程已结束；完成不等于质量通过，仍需查看结果、证据和门禁结论。" />
        <Stat label="失败" value={tasks.filter((task) => task.status === "失败").length} tip="口径：执行器异常、结果不完整或业务断言失败等任务级失败记录。" />
        <Stat label="已暂停" value={tasks.filter((task) => task.status === "已暂停").length} tip="口径：已暂停或已取消的普通任务；持久 Runtime 的细分状态以任务详情为准。" />
      </div>

      <Card title="任务列表">
        <Toolbar placeholder="搜索任务/类型" onSearch={setQuery} statusOptions={["全部状态", "进行中", "已完成", "失败", "已暂停"]} onStatusChange={setStatus}>
          <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/runs`}>质量运行历史</Link>
          <Btn v="ghost" disabled={!canEdit} onClick={() => { clearCompleted(); toast("已清理普通已完成任务"); }}>清理普通已完成任务</Btn>
        </Toolbar>
        <Table
          cols={["任务", "类型", "触发人", "进度", "状态", "开始时间"]}
          rows={list.map((task) => [
            task.name,
            task.type,
            task.trigger,
            ["repository-profile", "repository-design", "agent-capability", "quality-runtime", "retrieval-evaluation", "model-semantic-evaluation"].includes(task.kind ?? "")
              ? <span key="p" className="text-xs">{task.runtime?.statusLabel}</span>
              : <div key="p" className="flex w-28 items-center gap-2"><Progress value={task.progress} className="flex-1" /><span className="text-[11px] text-ink-500">{task.progress}%</span></div>,
            task.status,
            task.startedAt,
          ])}
          emptyGuide={{
            title: "暂无任务",
            description: "AI 生成、套件执行、仓库扫描、索引和质量运行都会在这里留下真实状态与证据。第一步：发起一个 AI 生成用例任务。",
            actionText: "去发起 AI 生成用例",
            onAction: () => navigate(`/project/${pid}/testcases/generate`),
            linkText: "去 API 套件执行",
            onLink: () => navigate(`/project/${pid}/api/suites`),
          }}
          actions={(index) => taskAction(list[index])}
        />
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `任务详情 · ${detail.name}` : ""}
        width="w-[480px] max-w-full"
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "任务 ID", value: detail.id },
          { label: "类型", value: detail.type },
          { label: "触发人", value: detail.trigger },
          { label: "状态", value: detail.runtime?.statusLabel ?? detail.status },
          ...(detail.kind === "knowledge-index" ? [
            { label: "已处理分块", value: `${detail.runtime?.processed ?? 0} / ${detail.runtime?.total ?? 0}` },
            { label: "嵌入模型", value: detail.runtime?.model ?? "-" },
            { label: "来源指纹", value: detail.runtime?.sourceHash ?? "-" },
          ] : []),
          { label: "开始时间", value: detail.startedAt },
          { label: "结束时间", value: detail.finishedAt ?? "-" },
        ] : []}
        footer={<><Btn v="ghost" onClick={() => { if (detail) downloadText(`${detail.id}.log`, detail.logs.join("\n")); toast("日志已导出"); }}>导出日志</Btn><Btn disabled={!canEdit || detail?.status === "进行中"} onClick={() => detail && retry(detail)}>新任务重试</Btn></>}
      >
        {detail && (
          <div className="space-y-3">
            <div><div className="mb-1 text-xs text-ink-500">执行进度</div><Progress value={detail.progress} /></div>
            <div>
              <div className="mb-1 text-xs text-ink-500">执行日志</div>
              <pre className="overflow-x-auto whitespace-pre-wrap rounded-md bg-slate-900 p-3 text-[11px] text-emerald-300">{detail.logs.join("\n")}</pre>
            </div>
            {detail.result && <div className="text-xs"><span className="text-ink-500">执行结果：</span>{detail.result}</div>}
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}
