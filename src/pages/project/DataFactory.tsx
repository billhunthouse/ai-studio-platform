import { Navigate, useLocation } from "react-router-dom";
import { dataFactoryApi, tasksApi } from "@/api";
import type { DataSet, DataTemplate, LedgerEnv, Task } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Stat, Table, Tag } from "@/components/ui";
import { EnvironmentsTab } from "./datafactory/EnvironmentsTab";
import { TemplatesTab } from "./datafactory/TemplatesTab";
import { DatasetsTab } from "./datafactory/DatasetsTab";
import { ToolboxTab } from "./datafactory/ToolboxTab";
import { VariableFunctionsTab } from "./datafactory/VariableFunctionsTab";
import { AiFactoryTab } from "./datafactory/AiFactoryTab";

type TabKey = "envs" | "templates" | "tasks" | "datasets" | "tools" | "functions" | "ai";

const PATH: Record<TabKey, string> = {
  envs: "data-factory/envs", templates: "data-factory/templates",
  tasks: "data-factory/tasks", datasets: "data-factory/datasets",
  tools: "data-factory/tools", functions: "data-factory/functions", ai: "data-factory/ai",
};

/**
 * 数据工厂（地基三）：模板化造数 + 数据分级 + run 级隔离 + TTL 回收。
 * 子 Tab 由 AppShell 统一渲染（菜单 tabs），本页只按路由渲染内容。
 */
export function DataFactory() {
  const { toast } = useApp();
  const { pathname } = useLocation();
  const pid = pathname.split("/")[2] ?? "";
  const tab = (Object.keys(PATH) as TabKey[]).find((k) => pathname.endsWith(`/${k}`));
  const { data: envs, reload: reloadEnvs } = useAsync(() => dataFactoryApi.environments(), [tab], [] as LedgerEnv[]);
  const { data: templates, reload: reloadTemplates } = useAsync(() => dataFactoryApi.templates(), [tab], [] as DataTemplate[]);
  const { data: datasets, reload: reloadDatasets } = useAsync(() => dataFactoryApi.datasets(), [tab], [] as DataSet[]);
  const { data: tasks, reload: reloadTasks } = useAsync(() => tasksApi.list(pid), [pid, tab], [] as Task[]);

  // 条件跳转必须放在全部 hooks 之后，避免 hooks 数量不一致
  if (!tab) return <Navigate to={`/project/${pid}/data-factory/templates`} replace />;
  const factoryTasks = tasks.filter((t) => t.type === "造数");

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-4 gap-4">
        <Stat label="环境" value={envs.length} />
        <Stat label="模板" value={templates.length} />
        <Stat label="数据产出" value={datasets.length} />
        <Stat label="造数任务" value={factoryTasks.length} />
      </div>

      <div className="text-[11px] text-ink-500">
        数据分级：工厂构造可用；脱敏生产数据导入需走合规流程（本期不支持）。
        参数化数据集零外部副作用；环境实例按 manifest 回收，残留进清单。
      </div>

      {tab === "envs" && <EnvironmentsTab envs={envs} reload={reloadEnvs} />}
      {tab === "templates" && <TemplatesTab templates={templates} envs={envs} reload={reloadTemplates} />}
      {tab === "tasks" && (
        <Card title="造数任务（复用任务框架，可在任务悬浮窗看实时进度）">
          <Table
            cols={["任务", "状态", "进度", "触发人", "开始时间", "结果"]}
            rows={factoryTasks.map((t) => [
              t.name,
              <Tag key="s" t={t.status} c={t.status === "已完成" ? "green" : t.status === "失败" ? "red" : "amber"} dot={false} />,
              `${t.progress}%`,
              t.trigger,
              t.startedAt,
              t.result ?? "—",
            ])}
            actions={(i) => (
              <Btn v="ghost" onClick={() => { tasksApi.retry(factoryTasks[i].id).then(() => { reloadTasks(); toast("已重试"); }).catch((e) => toast(e instanceof Error ? e.message : "重试失败")); }}>
                重试
              </Btn>
            )}
          />
          {factoryTasks.length === 0 && <div className="px-4 py-6 text-center text-xs text-ink-400">暂无造数任务</div>}
        </Card>
      )}
      {tab === "datasets" && <DatasetsTab datasets={datasets} reload={reloadDatasets} />}
      {tab === "tools" && <ToolboxTab />}
      {tab === "functions" && <VariableFunctionsTab />}
      {tab === "ai" && <AiFactoryTab />}
    </div>
  );
}