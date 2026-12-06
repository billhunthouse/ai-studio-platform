import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import type { Task } from "@/api/types";
import { useApp, useTasks } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { downloadText } from "@/lib/download";
import { Btn, Card, Progress, Stat, Table, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

/**
 * 任务中心（地基一 W3）：展示运行时任务与项目质量运行记录。
 * 历史演示数据（taskHistory 种子）不再混入——看到的每一条都有真实执行轨迹。
 */
export function TaskList() {
  const { pauseTask, retryTask, removeTask, clearCompleted, toast, isAdmin, projectRole } = useApp();
  const { pid } = useParams();
  const tasks = useTasks().filter(t => t.projectId === pid);
  const canEdit = isAdmin || projectRole === "管理员" || projectRole === "开发者";
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("全部状态");
  const [selectedDetail, setDetail] = useState<Task | null>(null);
  useEffect(() => setDetail(null), [pid]);
  const detail = tasks.find(t => t.id === selectedDetail?.id) ?? selectedDetail;

  const list = tasks.filter((t) => (status === "全部状态" || t.status === status) && (!query || t.name.includes(query) || t.type.includes(query)));

  const retry = (task: Task) => {
    // 仅支持登记了重放执行器的任务类型，其余后端返回 409 并由 store 统一提示
    retryTask(task.id);
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <Stat label="任务总数" value={tasks.length} />
        <Stat label="进行中" value={tasks.filter((t) => t.status === "进行中").length} />
        <Stat label="已完成" value={tasks.filter((t) => t.status === "已完成").length} />
        <Stat label="失败" value={tasks.filter((t) => t.status === "失败").length} />
        <Stat label="已暂停" value={tasks.filter((t) => t.status === "已暂停").length} />
      </div>

      <Card title="任务列表">
        <Toolbar placeholder="搜索任务/类型" onSearch={setQuery} statusOptions={["全部状态", "进行中", "已完成", "失败", "已暂停"]} onStatusChange={setStatus}>
          <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/runs`}>质量运行历史</Link>
          <Btn v="ghost" disabled={!canEdit} onClick={() => { clearCompleted(); toast("已清理普通已完成任务任务"); }}>清理普通已完成任务</Btn>
        </Toolbar>
        <Table
          cols={["任务", "类型", "触发人", "进度", "状态", "开始时间"]}
          rows={list.map((t) => [
            t.name,
            t.type,
            t.trigger,
            ["agent-capability", "quality-runtime", "retrieval-evaluation", "model-semantic-evaluation"].includes(t.kind ?? "") ? <span key="p" className="text-xs">{t.runtime?.statusLabel}</span> : <div key="p" className="flex items-center gap-2 w-28"><Progress value={t.progress} className="flex-1" /><span className="text-[11px] text-ink-500">{t.progress}%</span></div>,
            t.status,
            t.startedAt,
          ])}
          actions={(i) => list[i].kind === "agent-capability" ? (
            <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/capabilities?run=${encodeURIComponent(list[i].id)}`}>产物、审核与来源</Link>
          ) : list[i].kind === "model-semantic-evaluation" ? (
            <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/model-evaluations?run=${encodeURIComponent(list[i].id)}`}>模型评测证据</Link>
          ) : list[i].kind === "retrieval-evaluation" ? (
            <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/evaluations?run=${encodeURIComponent(list[i].id)}`}>评测结果与证据</Link>
          ) : list[i].kind === "quality-runtime" ? (
            <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/runtime?run=${encodeURIComponent(list[i].id)}`}>运行、审批与证据</Link>
          ) : list[i].type === "质量 Skill" && list[i].id.startsWith("QR-") ? (
            <Link className="text-sm text-brand-600" to={`/project/${pid}/quality/runs?run=${encodeURIComponent(list[i].id)}`}>质量结果</Link>
          ) : (
            <>
              <Btn v="ghost" onClick={() => setDetail(list[i])}>详情</Btn>
              {list[i].status === "进行中" ? (
                <Btn v="ghost" disabled={!canEdit || list[i].runtime?.status === "cancelling"} onClick={() => pauseTask(list[i].id)}>{list[i].kind === "knowledge-index" ? "请求取消" : "暂停"}</Btn>
              ) : (
                <Btn v="ghost" disabled={!canEdit} onClick={() => retry(list[i])}>重试</Btn>
              )}
              {list[i].kind !== "knowledge-index" && <Btn v="danger" disabled={!canEdit} onClick={() => { if (confirmDelete(list[i].name)) removeTask(list[i].id); }}>移除</Btn>}
            </>
          )}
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
            <div><div className="text-xs text-ink-500 mb-1">执行进度</div><Progress value={detail.progress} /></div>
            <div>
              <div className="text-xs text-ink-500 mb-1">执行日志</div>
              <pre className="bg-slate-900 text-emerald-300 rounded-md p-3 text-[11px] overflow-x-auto whitespace-pre-wrap">{detail.logs.join("\n")}</pre>
            </div>
            {detail.result && <div className="text-xs"><span className="text-ink-500">执行结果：</span>{detail.result}</div>}
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}
