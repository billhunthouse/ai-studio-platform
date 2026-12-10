import { useState } from "react";
import { usageApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { Bars, Card, Empty, Select, Stat, Table, Tag } from "@/components/ui";

const RANGES = [["7", "近 7 天"], ["30", "近 30 天"], ["90", "近 90 天"]];

function fmt(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return String(n);
}

/** 用量统计（批次 7）：只做透明化，不做计费与限额 */
export function Usage() {
  const [days, setDays] = useState("30");
  const { data, loading } = useAsync(() => usageApi.summary(Number(days)), [days], null);
  const empty = !loading && data != null && data.calls === 0;
  const recent = (data?.trend ?? []).slice(-14);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div className="text-[11px] text-ink-500">口径：只统计成功的模型调用；不做计费与额度限制，仅用于透明化成本与效果。</div>
        <Select opts={RANGES.map(([, label]) => label)} value={RANGES.find(([v]) => v === days)?.[1] ?? "近 30 天"}
          onChange={(e) => setDays(RANGES.find(([, label]) => label === e.target.value)?.[0] ?? "30")} />
      </div>

      <div className="grid grid-cols-4 gap-4">
        <Stat label="总 Token" value={loading ? "…" : fmt(data?.totalTokens ?? 0)}
          tip="口径：所选范围内全部成功调用的输入 + 输出 token 之和。" />
        <Stat label="调用次数" value={loading ? "…" : String(data?.calls ?? 0)}
          tip="口径：所选范围内的模型调用次数（一次请求计一次，含工具循环中的每一轮）。" />
        <Stat label="输入 / 输出" value={loading ? "…" : `${fmt(data?.totalPrompt ?? 0)} / ${fmt(data?.totalCompletion ?? 0)}`}
          tip="口径：输入 token（提示词+上下文）与输出 token（模型生成）分别统计。" />
        <Stat label="AI 用例采纳率" value={loading ? "…" : data?.adoption.rate != null ? `${(data.adoption.rate * 100).toFixed(1)}%` : "—"}
          hint={data ? `${data.adoption.adopted} / ${data.adoption.total} 条 AI 用例已通过评审` : undefined}
          tip="口径：AI 生成来源的用例中状态为「通过」的数量 ÷ AI 生成来源用例总数；手工用例不计入分母。无 AI 用例时显示「—」。" />
      </div>

      <Card title={days === "7" ? "近 7 天 Token 趋势" : `近 ${days} 天 Token 趋势（最近 14 天）`}>
        {empty ? (
          <Empty title="暂无调用记录" description="所选时间范围内没有任何模型调用。发起一次 AI 生成（如需求拆分、用例生成）后即可看到数据。" />
        ) : (
          <Bars data={recent.map((p) => p.tokens)} labels={recent.map((p) => p.date.slice(5))} />
        )}
      </Card>

      <div className="grid grid-cols-2 gap-4">
        <Card title="按模型">
          {data?.byModel.length ? (
            <Table
              cols={["模型", "调用次数", "输入", "输出", "合计"]}
              rows={data.byModel.map((m) => [m.model, String(m.calls), fmt(m.prompt), fmt(m.completion), fmt(m.tokens)])}
            />
          ) : <Empty text="暂无数据" />}
        </Card>
        <Card title="按项目">
          {data?.byProject.length ? (
            <Table
              cols={["项目", "Token"]}
              rows={data.byProject.map((p) => [p.projectId, fmt(p.tokens)])}
            />
          ) : <Empty text="暂无数据" />}
        </Card>
      </div>

      {data && data.adoption.total > 0 && (
        <Card title="AI 用例采纳">
          <div className="flex flex-wrap items-center gap-3 text-[12px] text-ink-600">
            <Tag t={`AI 生成 ${data.adoption.total} 条`} c="blue" dot={false} />
            <Tag t={`已通过 ${data.adoption.adopted} 条`} c="green" dot={false} />
            <span>采纳率 {data.adoption.rate != null ? `${(data.adoption.rate * 100).toFixed(1)}%` : "—"}</span>
            <span className="text-[11px] text-ink-400">说明：仅以「状态=通过」作为采纳口径；待评审与草稿不计入采纳。</span>
          </div>
        </Card>
      )}
    </div>
  );
}
