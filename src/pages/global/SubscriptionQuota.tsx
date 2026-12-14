import { useEffect, useState } from "react";
import { profileApi } from "@/api/profile";
import type { CodexQuota } from "@/api/types";
import { Btn, Card, Progress, Tag } from "@/components/ui";

function duration(minutes: number | null, slot: string) {
  if (!minutes) return slot === "primary" ? "主额度窗口" : "次额度窗口";
  if (minutes === 10080) return "每周额度";
  if (minutes % 1440 === 0) return minutes / 1440 + " 天额度";
  if (minutes % 60 === 0) return minutes / 60 + " 小时额度";
  return minutes + " 分钟额度";
}

function time(value: string | number) {
  return new Date(value).toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false });
}

export function SubscriptionQuota() {
  const [data, setData] = useState<CodexQuota | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    profileApi.codexQuota().then(value => {
      if (active) setData(value);
    }).catch((cause: unknown) => {
      if (active) {
        setData(null);
        setError(cause instanceof Error ? cause.message : "额度读取失败");
      }
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);

  return <Card title="Codex 订阅额度" extra={<Btn size="sm" v="secondary" loading={loading}
    onClick={() => setRevision(value => value + 1)}>刷新额度</Btn>}>
    {error && <p role="alert" className="text-sm text-amber-700">{error}</p>}
    {loading && !data && <p role="status" className="text-sm text-ink-500">正在读取绑定账号的额度…</p>}
    {data && <>
      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs text-ink-500">
        {data.plan && <Tag t={data.plan} c="blue" dot={false} />}
        <span>更新于 {time(data.checkedAt)} · 查询结果缓存 30 秒</span>
      </div>
      <div className="grid gap-5 md:grid-cols-2">{data.windows.map(window =>
        <div key={window.bucket + ":" + window.slot} className="min-w-0">
          <div className="flex items-baseline justify-between gap-4">
            <span className="text-sm font-medium">{window.bucket === "codex" ? "" : window.bucket + " · "}{duration(window.minutes, window.slot)}</span>
            <strong className="tabular-nums text-ink-900">剩余 {window.remaining}%</strong>
          </div>
          <Progress className="my-2" value={window.remaining} />
          <div className="flex flex-wrap justify-between gap-1 text-xs text-ink-500">
            <span>已用 {window.used}%</span><span>{window.resetsAt == null ? "重置时间未提供" : time(window.resetsAt * 1000) + " 重置"}</span>
          </div>
        </div>)}</div>
    </>}
    <a className="mt-4 inline-block text-xs font-medium text-brand-600" href="https://chatgpt.com/codex/settings/usage"
      target="_blank" rel="noreferrer">打开 ChatGPT 官方用量页 ↗</a>
  </Card>;
}
