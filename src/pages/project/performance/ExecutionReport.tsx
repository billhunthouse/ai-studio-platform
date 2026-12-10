/** 压测执行详情：实时/历史趋势、按事务指标、SLA 判定与 AI 解读。 */
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { perfApi } from "@/api";
import type { PerfExecution, PerfMetricsSnapshot } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Stat, Table, Tag } from "@/components/ui";
import { RealtimeMonitor } from "./RealtimeMonitor";
import { EXEC_TONE, verdictTone } from "./perfMeta";

const GRAFANA_URL = import.meta.env.VITE_GRAFANA_URL as string | undefined;

export function ExecutionReport() {
  const { runId = "" } = useParams();
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const { data: execution, loading, reload } = useAsync<PerfExecution | null>(
    () => perfApi.execution(runId).catch(() => null), [runId], null);
  const [metrics, setMetrics] = useState<PerfMetricsSnapshot | null>(null);
  const [windowSize, setWindowSize] = useState("60");
  const [paused, setPaused] = useState(false);
  const [aiBusy, setAiBusy] = useState(false);

  const live = execution?.status === "运行中" || execution?.status === "排队中";

  useEffect(() => {
    let alive = true;
    const pull = () => {
      perfApi.metrics(runId).then((next) => { if (alive && !paused) setMetrics(next); }).catch(() => null);
      if (execution?.status === "运行中" || execution?.status === "排队中") reload();
    };
    pull();
    const timer = window.setInterval(pull, live && !paused ? 2000 : 15000);
    return () => { alive = false; window.clearInterval(timer); };
  }, [runId, live, paused, reload, execution?.status]);

  const stop = async () => {
    try {
      await perfApi.stop(runId);
      toast("已请求停止");
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "停止失败");
    }
  };

  const analyze = async () => {
    setAiBusy(true);
    try {
      const result = await perfApi.runAiAnalysis(runId);
      if (!result.available) toast(result.message ?? "模型不可用");
      reload();
    } catch (e) {
      toast(e instanceof Error ? e.message : "解读失败");
    } finally {
      setAiBusy(false);
    }
  };

  if (loading && !execution) return <div className="text-[12px] text-ink-400">加载中…</div>;
  if (!execution) return <div className="text-[12px] text-ink-400">执行记录不存在</div>;

  const sla = execution.sla;
  const ai = execution.aiAnalysis;

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-5 gap-4">
        <Stat label="状态" value={<Tag t={execution.status} c={EXEC_TONE[execution.status] ?? "gray"} dot={false} />} />
        <Stat label="样本数" value={execution.samples} />
        <Stat label="错误率" value={`${execution.errorRate}%`} />
        <Stat label="P95" value={`${execution.p95}ms`} />
        <Stat label="TPS" value={execution.tps} />
      </div>

      <Card
        title={`执行 · ${execution.scenarioName}（${execution.id}）`}
        extra={
          <div className="flex items-center gap-2">
            {GRAFANA_URL && (
              <a className="text-[12px] text-brand-600" href={GRAFANA_URL} target="_blank" rel="noreferrer">在 Grafana 中查看</a>
            )}
            <Btn v="secondary" size="sm" onClick={() => navigate(`/project/${projectId}/perf/scenarios`)}>压测场景</Btn>
            {live && <Btn v="danger" size="sm" onClick={() => void stop()}>停止</Btn>}
          </div>
        }
      >
        <div className="grid grid-cols-2 gap-3 text-[12px] md:grid-cols-4">
          <Field label="开始时间" as="div">{execution.startedAt}</Field>
          <Field label="结束时间" as="div">{execution.finishedAt || "—"}</Field>
          <Field label="P90 / P99" as="div">{execution.p90}ms / {execution.p99}ms</Field>
          <Field label="触发" as="div">{(execution as PerfExecution & { trigger?: string }).trigger || "手动"}</Field>
        </div>
        {execution.error && (
          <pre className="mt-3 max-h-40 overflow-auto rounded-lg bg-rose-50 p-2 text-[11px] text-rose-700">{execution.error}</pre>
        )}
      </Card>

      <RealtimeMonitor
        points={metrics?.points ?? []}
        window={windowSize}
        onWindow={setWindowSize}
        paused={paused}
        onTogglePause={() => setPaused((v) => !v)}
        note={metrics?.note}
      />

      <Card title="按业务步骤聚合" extra={<span className="text-[11px] text-ink-400">P95 按步骤统计，错误率计入断言失败</span>}>
        <Table
          cols={["步骤", "请求数", "错误率", "P95", "TPS"]}
          rows={(metrics?.transactions ?? []).map((t) => [
            <span className="font-medium text-ink-800">{t.name}</span>,
            <span className="tabular-nums">{t.count}</span>,
            <span className="tabular-nums">{t.errorRate}%</span>,
            <span className="tabular-nums">{t.p95}ms</span>,
            <span className="tabular-nums">{t.tps}</span>,
          ])}
          empty="本次执行没有按步骤聚合的数据"
        />
      </Card>

      <Card
        title="SLA 判定"
        extra={sla ? <Tag t={sla.verdict} c={verdictTone(sla.verdict)} dot={false} /> : undefined}
      >
        {!sla ? (
          <div className="py-4 text-center text-[12px] text-ink-400">
            执行尚未结束，完成后展示判定结论
          </div>
        ) : (
          <>
            <Table
              cols={["指标", "实测", "阈值", "结论"]}
              rows={sla.items.map((item) => [
                <span className="font-medium text-ink-800">{item.label}</span>,
                <span className="tabular-nums">{item.actual}</span>,
                <span className="tabular-nums text-ink-500">{item.threshold}</span>,
                <Tag t={item.pass ? "达标" : "未达标"} c={item.pass ? "green" : "red"} dot={false} />,
              ])}
            />
            <div className="mt-2 text-[11px] text-ink-500">{sla.note}</div>
            {sla.k6ThresholdPassed === false && (
              <div className="mt-2 rounded-lg bg-amber-50 px-3 py-2 text-[11px] text-amber-700">
                脚本内的 k6 阈值结论为未通过，与平台判定不一致；平台以实测值重新计算为准。
              </div>
            )}
            <div className="mt-2 rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-500">
              判定结论由代码计算，模型仅提供归因参考；结论为回归范围线索，不直接作为门禁阻断。
            </div>
          </>
        )}
      </Card>

      <Card
        title="AI 解读"
        extra={<Btn v="secondary" size="sm" loading={aiBusy} disabled={live} onClick={() => void analyze()}>生成解读</Btn>}
      >
        {!ai ? (
          <div className="py-4 text-center text-[12px] text-ink-400">
            尚未生成解读。模型会基于已算好的指标与判定，给出瓶颈归因与优化建议。
          </div>
        ) : !ai.available ? (
          <div className="py-4 text-center text-[12px] text-ink-400">{ai.message}</div>
        ) : (
          <div className="space-y-2">
            <div className="text-[12px] text-ink-700">{ai.summary}</div>
            <ul className="list-disc pl-5 text-[12px] text-ink-600">
              {(ai.suggestions ?? []).map((s) => <li key={s}>{s}</li>)}
            </ul>
            {ai.conflict && (
              <div className="rounded-lg bg-amber-50 px-3 py-2 text-[11px] text-amber-700">
                模型对判定结论有异议，已按代码判定为准。
              </div>
            )}
            <div className="text-[11px] text-ink-400">
              {ai.model ? `模型：${ai.model} · ` : ""}{ai.createdAt ?? ""}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
