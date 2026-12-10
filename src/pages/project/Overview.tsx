import { projectsApi, tasksApi } from "@/api";
import type { Project } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { useNavigate } from "react-router-dom";
import { Bars, Card, Empty, Stat, Table } from "@/components/ui";

export function Overview() {
  const { projectId } = useApp();
  const navigate = useNavigate();
  const { data: project } = useAsync<Project | null>(() => projectsApi.get(projectId).then((p) => p ?? null), [projectId], null);
  const { data: tasks } = useAsync(() => tasksApi.list(projectId), [projectId], []);

  if (!project) return <div className="h-40 grid place-items-center text-xs text-ink-500">加载中…</div>;

  const isFresh = !project.requirementCount && !project.caseCount && !project.apiCount;

  return (
    <div className="space-y-4">
      {isFresh && (
        <Card>
          <Empty
            title="项目还没有内容"
            description="这里是项目概览，汇总需求、用例、接口与执行情况。第一步：接入代码仓库自动挖掘需求，或先到「需求管理」手工新建一条需求。"
            actionText="接入仓库"
            onAction={() => navigate(`/project/${projectId}/repos`)}
            linkText="去需求管理"
            onLink={() => navigate(`/project/${projectId}/requirements`)}
          />
        </Card>
      )}
      <div className="grid grid-cols-5 gap-4">
        <Stat label="需求数" value={project.requirementCount} delta="4" tip="口径：当前项目需求记录总数（含主需求与子需求），实时统计。" />
        <Stat label="用例数" value={project.caseCount} delta="86" tip="口径：当前项目测试用例总数（功能/API/自动化），实时统计。" />
        <Stat label="接口数" value={project.apiCount} tip="口径：当前项目接口定义总数（含手工新建、OpenAPI 导入、扫描同步），实时统计。" />
        <Stat label="生成任务" value={project.taskCount} tip="口径：当前项目异步任务记录总数（AI 生成/执行/扫描等），实时统计。" />
        <Stat label="测试通过率" value={`${project.passRate}%`} delta="1.2%" tip="口径：通过用例 ÷ 实际执行用例。说明：当前取项目登记值，尚未接入实时执行汇总，实时结果见「任务与报告」。" />
      </div>

      <div className="grid grid-cols-3 gap-4">
        <Card title="近 7 日执行通过率" className="col-span-2">
          <Bars data={[82, 88, 76, 91, 85, 94, 90]} color="bg-emerald-500" />
          <div className="mt-2 text-[10px] leading-4 text-ink-400">口径：按日统计执行通过率（通过 ÷ 实际执行，跳过不计）。当前为示例数据，接入真实执行汇总后自动替换。</div>
        </Card>
        <Card title="用例分布">
          {[["API", 58, "bg-brand-500"], ["WebUI", 24, "bg-indigo-500"], ["App", 12, "bg-violet-500"], ["手工", 6, "bg-ink-400"]].map(([l, v, c]) => (
            <div key={l as string} className="mb-3 text-xs">
              <div className="flex justify-between mb-1"><span>{l}</span><span>{v}%</span></div>
              <div className="h-2 bg-ink-100 rounded"><div className={`h-2 rounded ${c}`} style={{ width: `${v}%` }} /></div>
            </div>
          ))}
        </Card>
      </div>

      <Card title="最近活动">
        <Table cols={["时间", "成员", "动作", "对象", "状态"]} rows={[["10:24", "李娜", "生成原型图", "REQ-021 会员中心", "已完成"], ["09:58", "王磊", "执行套件", "支付回调回归", "失败"], ["09:12", "赵敏", "评审用例", "登录模块", "通过"]]} />
      </Card>

      <Card title="项目成员">
        <div className="flex gap-3 flex-wrap">
          {project.members.map((m) => (
            <div key={m.userId} className="flex items-center gap-2 px-3 py-2 border border-line rounded-md text-xs">
              <div className="w-6 h-6 rounded-full bg-brand-500 text-white grid place-items-center text-[10px]">{m.name.slice(0, 1)}</div>
              {m.name}
              <span className="text-ink-500">{m.role}</span>
            </div>
          ))}
        </div>
      </Card>

      <Card title="最近任务">
        <Table cols={["任务", "类型", "触发人", "进度", "状态"]} rows={tasks.slice(0, 3).map((t) => [t.name, t.type, t.trigger, `${t.progress}%`, t.status])} />
      </Card>
    </div>
  );
}
