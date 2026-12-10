import { useState } from "react";
import { SubscriptionQuota } from "./SubscriptionQuota";
import { useNavigate } from "react-router-dom";
import { dashboardApi, usageApi } from "@/api";
import type { DashboardData } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Bars, Btn, Card, Empty, Icon, Select, Skeleton, Stat, Tag } from "@/components/ui";
import { ProjectCreateModal, OnboardingChecklist } from "@/components/business";

const STAT_META = [
  { icon: "folder" as const, hint: "当前可访问的项目" },
  { icon: "sparkles" as const, hint: "较上周 +18%" },
  { icon: "check" as const, hint: "近 7 天执行结果" },
  { icon: "database" as const, hint: "较上月 -24%" },
];

/** 统计口径说明（与后端实际计算逻辑逐条核对；汇总卡当前为种子基线，如实标注） */
const STAT_TIPS: Record<string, string> = {
  "我的项目": "口径：统计当前账号可访问的项目总数。说明：该卡为平台汇总展示（初始为示例基线），实时项目数以「我的项目」列表为准。",
  "本周生成用例": "口径：统计本周 AI 生成并落库的用例数。说明：该卡为平台汇总展示（初始为示例基线），实时生成记录见「任务与报告」。",
  "测试通过率": "口径：通过用例 ÷ 实际执行用例（跳过不计）。说明：该卡为平台汇总展示（初始为示例基线），项目级通过率见「项目概览」。",
  "本月 Token 消耗": "口径：本月全部 AI 调用的输入+输出 Token 合计。说明：该卡为平台汇总展示（初始为示例基线），按日明细见下方趋势图。",
};

export function Dashboard() {
  const [createOpen, setCreateOpen] = useState(false);
  const { data, loading, error, reload } = useAsync<DashboardData | null>(() => dashboardApi.get(), [], null);
  const navigate = useNavigate();
  const { projectId } = useApp();
  // 工作台 Token 趋势读真实用量（批次 7）：无记录时显示空态，不展示示例基线
  const { data: usage } = useAsync(() => usageApi.summary(7), [], null);

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-44 w-full rounded-2xl" />
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-32 rounded-card" />)}</div>
        <div className="grid gap-4 xl:grid-cols-3"><Skeleton className="h-72 rounded-card xl:col-span-2" /><Skeleton className="h-72 rounded-card" /></div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <Card>
        <div className="flex min-h-60 flex-col items-center justify-center gap-3 text-center">
          <div className="grid h-11 w-11 place-items-center rounded-full bg-rose-50 text-rose-600"><Icon name="activity" size={20} /></div>
          <div className="text-[14px] font-medium text-ink-800">工作台加载失败</div>
          <div className="max-w-md text-[12px] leading-5 text-ink-500">{error ?? "请检查网络或后端服务后重试。"}</div>
          <Btn size="sm" onClick={reload}>重新加载</Btn>
        </div>
      </Card>
    );
  }

  const totalTokens = data.tokenTrend.reduce((sum, value) => sum + value, 0);
  const realTokens = ((usage?.totalTokens ?? 0) / 1_000_000);

  return (
    <div className="space-y-4">
      <section className="relative overflow-hidden rounded-2xl bg-ink-950 p-6 text-white shadow-card">
        <div className="app-grid-bg pointer-events-none absolute inset-0 opacity-25" />
        <div className="pointer-events-none absolute -right-16 -top-24 h-64 w-64 rounded-full bg-brand-500/25 blur-3xl" />
        <div className="relative flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-[10px] font-medium text-ink-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              系统运行正常
              <span className="text-ink-500">·</span>
              <span>2 个任务进行中</span>
            </div>
            <h2 className="mt-4 text-[26px] font-semibold tracking-[-0.03em]">早上好，张伟</h2>
            <p className="mt-2 max-w-xl text-[13px] leading-6 text-ink-300">
              你有 <span className="font-medium text-white">5 项待办</span>、<span className="font-medium text-white">2 个生成任务</span>正在运行。建议先处理支付中台的接口回归失败。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Btn onClick={() => navigate(`/project/${projectId}/requirements`)}>+ 新建需求</Btn>
            <Btn v="secondary" disabled={!projectId} onClick={() => navigate("/project/" + projectId + "/quality")}>质量工作台</Btn>
            <Btn v="secondary" onClick={() => navigate(`/project/${projectId}/testcases/generate`)}>+ 新建生成任务</Btn>
            <Btn className="border-white/10 bg-white/5 text-ink-200 hover:bg-white/10 hover:text-white" onClick={() => navigate(`/project/${projectId}/ai/workflow`)}>+ 新建工作流</Btn>
          </div>
        </div>
      </section>

      <OnboardingChecklist projects={data.projects} onCreateProject={() => setCreateOpen(true)} />
      {data.canReadCodexQuota && <SubscriptionQuota />}

      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {data.stats.map((stat, index) => (
          <Stat key={stat.label} label={stat.label} value={stat.value} delta={stat.delta} up={stat.up} hint={STAT_META[index]?.hint} tip={STAT_TIPS[stat.label]} icon={<Icon name={STAT_META[index]?.icon ?? "activity"} size={16} />} />
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card
          title="Token 与算力消耗趋势（演示数据）"
          className="xl:col-span-2"
          extra={<Select opts={["近 7 天"]} />}
        >
          {!usage || usage.calls === 0 ? (
            <div className="grid h-44 place-items-center text-center text-[12px] text-ink-500">
              暂无调用记录
              <div className="mt-1 text-[11px] text-ink-400">发起一次 AI 生成（需求拆分 / 用例生成）后即可看到真实消耗</div>
            </div>
          ) : (
            <>
              <div className="mb-2 flex items-end justify-between gap-4">
                <div>
                  <div className="text-[11px] text-ink-500">近 7 天累计</div>
                  <div className="mt-1 flex items-baseline gap-2">
                    <span className="tabular-nums text-[24px] font-semibold tracking-[-0.03em] text-ink-900">{realTokens.toFixed(2)}M</span>
                    <span className="text-[11px] text-ink-500">{usage.calls} 次调用</span>
                  </div>
                </div>
              </div>
              <Bars data={usage.trend.map((p) => p.tokens)} labels={usage.trend.map((p) => p.date.slice(5))} />
              <div className="mt-2 text-[10px] leading-4 text-ink-400">口径：按日汇总全部成功模型调用的输入 + 输出 token；无调用的日期计 0。</div>
            </>
          )}
        </Card>

        <Card title="告警提示" extra={<span className="text-[11px] text-ink-500">{data.alerts.length} 条</span>}>
          <div className="space-y-1">
            {data.alerts.map((alert) => (
              <div key={alert.text} className="flex items-start gap-2.5 rounded-lg px-2 py-3 transition-colors hover:bg-ink-50">
                <Tag t={alert.level} />
                <div className="min-w-0 flex-1 text-[12px] leading-5 text-ink-700">{alert.text}</div>
                <Icon name="chevron-right" size={14} className="mt-0.5 shrink-0 text-ink-300" />
              </div>
            ))}
            {data.alerts.length === 0 && <div className="py-10 text-center text-[12px] text-ink-500">暂无告警</div>}
          </div>
        </Card>
      </div>

      <div className="grid gap-4 xl:grid-cols-3">
        <Card title="我的项目" extra={
          <div className="flex items-center gap-3">
            <button onClick={() => setCreateOpen(true)} className="text-[11px] font-medium text-brand-600 hover:text-brand-700">+ 新建项目空间</button>
            {projectId && <button onClick={() => navigate("/project/" + projectId + "/overview")} className="text-[11px] font-medium text-brand-600 hover:text-brand-700">进入项目</button>}
          </div>
        }>
          <div className="space-y-1">
            {data.projects.length === 0 && (
              <Empty
                title="还没有项目"
                description="项目是测试工作的空间：需求、用例、接口、执行都在项目里。第一步：新建一个项目空间。"
                actionText="新建项目空间"
                onAction={() => setCreateOpen(true)}
              />
            )}
            {data.projects.map((project) => (
              <button key={project.id} onClick={() => navigate(`/project/${project.id}/overview`)} className="group flex w-full items-center gap-3 rounded-lg px-2 py-2.5 text-left transition-colors hover:bg-ink-50">
                <span className="grid h-8 w-8 place-items-center rounded-lg bg-brand-50 text-[11px] font-semibold text-brand-600">{project.name.slice(0, 1)}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-[12px] font-medium text-ink-800">{project.name}</span>
                  <span className="mt-0.5 block text-[11px] text-ink-500">{project.caseCount} 条用例</span>
                </span>
                <Icon name="chevron-right" size={14} className="text-ink-300 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-500" />
              </button>
            ))}
            <button onClick={() => setCreateOpen(true)}
              className="flex w-full items-center gap-2 rounded-lg border border-dashed border-ink-200 px-2 py-2.5 text-left text-[11px] text-ink-500 transition-colors hover:border-brand-300 hover:text-brand-600">
              <span className="grid h-8 w-8 place-items-center rounded-lg bg-ink-50 text-[13px]">+</span>
              新建项目空间（可关联代码仓库地址）
            </button>
          </div>
        </Card>

        <ProjectCreateModal open={createOpen} onClose={() => setCreateOpen(false)} />

        <Card title="待办任务" extra={<span className="text-[11px] text-ink-500">{data.todos.length} 项</span>}>
          <div className="space-y-1">
            {data.todos.map((todo) => (
              <label key={todo} className="flex cursor-pointer items-start gap-2.5 rounded-lg px-2 py-2.5 text-[12px] leading-5 text-ink-700 hover:bg-ink-50">
                <input type="checkbox" className="mt-1 h-3.5 w-3.5 rounded border-ink-300 accent-brand-500" />
                <span>{todo}</span>
              </label>
            ))}
            {data.todos.length === 0 && <div className="py-10 text-center text-[12px] text-ink-500">今天没有待办</div>}
          </div>
        </Card>

        <Card title="近期动态">
          <div className="space-y-3">
            {data.activities.map((activity, index) => (
              <div key={`${activity.user}-${activity.action}`} className="flex items-start gap-2.5">
                <span className={`mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-full text-[10px] font-semibold ${index % 2 === 0 ? "bg-brand-50 text-brand-600" : "bg-emerald-50 text-emerald-700"}`}>{activity.user.slice(0, 1)}</span>
                <div className="min-w-0 flex-1">
                  <div className="text-[12px] leading-5 text-ink-700"><span className="font-medium text-ink-900">{activity.user}</span> {activity.action}</div>
                  <div className="mt-0.5 text-[11px] text-ink-500">{activity.time}</div>
                </div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  );
}
