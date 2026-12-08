import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Task } from "@/api/types";
import { useApp, useTasks } from "@/store/app";
import { confirmDelete } from "@/lib/confirm";
import { downloadText } from "@/lib/download";
import { Btn, Card, Progress, Stat, Table, Toolbar } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

/**
 * 任务中心（地基一 W3）：只展示真实任务记录（tasks 集合，全局轮询数据源）。
 * 历史演示数据（taskHistory 种子）不再混入——看到的每一条都有真实执行轨迹。
 */
export function TaskList() {
  const { pauseTask, retryTask, removeTask, clearCompleted, toast, projectId } = useApp();
  const navigate = useNavigate();
  const tasks = useTasks();
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("全部状态");
  const [detail, setDetail] = useState<Task | null>(null);

  const list = tasks.filter((t) => (status === "全部状态" || t.status === status) && (!query || t.name.includes(query) || t.type.includes(query)));

  const retry = (task: Task) => {
    // 仅支持登记了重放执行器的任务类型，其余后端返回 409 并由 store 统一提示
    retryTask(task.id);
  };

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="任务总数" value={tasks.length} tip="口径：当前项目任务记录总数（AI 生成/套件执行/扫描等），按任务表实时计数。" />
        <Stat label="进行中" value={tasks.filter((t) => t.status === "进行中").length} tip="口径：状态为「进行中」的任务数，实时计数；含暂停后续跑的子任务。" />
        <Stat label="已完成" value={tasks.filter((t) => t.status === "已完成").length} tip="口径：状态为「已完成」的任务数，实时计数；含执行后有失败用例的任务（完成≠全部通过）。" />
        <Stat label="失败" value={tasks.filter((t) => t.status === "失败").length} tip="口径：状态为「失败」的任务数（任务级失败，如执行器异常），实时计数。" />
        <Stat label="已暂停" value={tasks.filter((t) => t.status === "已暂停").length} tip="口径：状态为「已暂停」的任务数，实时计数；可在列表中恢复或重试。" />
      </div>

      <Card title="任务列表">
        <Toolbar placeholder="搜索任务/类型" onSearch={setQuery} statusOptions={["全部状态", "进行中", "已完成", "失败", "已暂停"]} onStatusChange={setStatus}>
          <Btn v="ghost" onClick={() => { clearCompleted(); toast("已清理已完成任务"); }}>清理已完成</Btn>
        </Toolbar>
        <Table
          cols={["任务", "类型", "触发人", "进度", "状态", "开始时间"]}
          rows={list.map((t) => [
            t.name,
            t.type,
            t.trigger,
            <div key="p" className="flex items-center gap-2 w-28"><Progress value={t.progress} className="flex-1" /><span className="text-[11px] text-ink-500">{t.progress}%</span></div>,
            t.status,
            t.startedAt,
          ])}
          emptyGuide={{
            title: "暂无任务",
            description: "这里是任务中心，AI 生成、套件执行、仓库扫描等异步任务都会出现在这里并实时推进。第一步：发起一个 AI 生成用例任务试试。",
            actionText: "去发起 AI 生成用例",
            onAction: () => navigate(`/project/${projectId}/testcases/generate`),
            linkText: "去 API 套件执行",
            onLink: () => navigate(`/project/${projectId}/api/suites`),
          }}
          actions={(i) => (
            <>
              <Btn v="ghost" onClick={() => setDetail(list[i])}>详情</Btn>
              {list[i].status === "进行中" ? (
                <Btn v="ghost" onClick={() => pauseTask(list[i].id)}>暂停</Btn>
              ) : (
                <Btn v="ghost" onClick={() => retry(list[i])}>重试</Btn>
              )}
              <Btn v="danger" onClick={() => { if (confirmDelete(list[i].name)) removeTask(list[i].id); }}>移除</Btn>
            </>
          )}
        />
      </Card>

      <DetailDrawer
        open={!!detail}
        title={detail ? `任务详情 · ${detail.name}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "任务 ID", value: detail.id },
          { label: "类型", value: detail.type },
          { label: "触发人", value: detail.trigger },
          { label: "状态", value: detail.status },
          { label: "开始时间", value: detail.startedAt },
          { label: "结束时间", value: detail.finishedAt ?? "-" },
        ] : []}
        footer={<><Btn v="ghost" onClick={() => { if (detail) downloadText(`${detail.id}.log`, detail.logs.join("\n")); toast("日志已导出"); }}>导出日志</Btn><Btn onClick={() => detail && retry(detail)}>重试</Btn></>}
      >
        {detail && (
          <div className="space-y-3">
            <div><div className="text-xs text-ink-500 mb-1">执行进度</div><Progress value={detail.progress} /></div>
            <div>
              <div className="text-xs text-ink-500 mb-1">执行日志</div>
              <pre className="bg-slate-900 text-emerald-300 rounded-md p-3 text-[11px] overflow-x-auto whitespace-pre-wrap">{detail.logs.join("\n")}</pre>
            </div>
            {detail.result && <div className="text-xs"><span className="text-ink-500">产物：</span>{detail.result}</div>}
          </div>
        )}
      </DetailDrawer>
    </div>
  );
}
