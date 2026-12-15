import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import type { TestCase, UiRunProcess } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";
import { StepShotsGallery } from "@/components/business";
import { useApp } from "@/store/app";
import { uiRunActive, uiRunLabel, uiRunProgress, uiRunVerdict, uiStepLabel } from "./webui/uiRunProcess";
import { useUiRunProcess } from "./webui/useUiRunProcess";

type Props = {
  target: TestCase | null; writeFlow: boolean; onClose: () => void;
  onDone: (id: string, verdict: string) => void;
};

export function CaseListUiRunModal(props: Props) {
  const { pid } = useParams<{ pid: string }>();
  return props.target && pid ? <ExecutionDialog key={`${pid}:${props.target.id}`} {...props} target={props.target} pid={pid} /> : null;
}

function ExecutionDialog({ pid, target, writeFlow, onClose, onDone }: Props & { pid: string; target: TestCase }) {
  const navigate = useNavigate();
  const { toast, isAdmin, projectRole, projectId } = useApp();
  const canStart = isAdmin || (projectId === pid && ["管理员", "开发者"].includes(projectRole));
  const [force, setForce] = useState(false);
  const process = useUiRunProcess(pid, target.id);
  const { run, loading, starting, uncertain, error, recovered, start, refresh } = process;
  const notified = useRef("");
  const callbacks = useRef({ onDone, toast });
  callbacks.current = { onDone, toast };
  useEffect(() => {
    if (!run || uiRunActive(run) || notified.current === run.jobId) return;
    notified.current = run.jobId;
    setForce(false);
    if (run.status === "completed" && run.result) {
      callbacks.current.onDone(target.id, run.result.verdict);
      callbacks.current.toast(`UI 执行结束：${run.result.verdict} · 断言 ${run.result.assertionsPassed}/${run.result.assertions}`);
    }
  }, [run, target.id]);
  const active = uiRunActive(run);
  const label = loading ? "正在恢复运行状态" : uncertain ? "启动结果待确认" : uiRunLabel(run, starting);
  return <Modal open title={`UI 自动化执行 · ${target.id}`} width="max-w-4xl" onClose={onClose} footer={<>
    <Btn v="ghost" onClick={onClose}>{active || uncertain || starting ? "关闭（后台继续）" : "关闭"}</Btn>
    <Btn v="secondary" disabled={starting || loading} onClick={() => void refresh()}>查询状态</Btn>
    <Btn v="secondary" onClick={() => navigate(`/project/${pid}/webui/runs`)}>打开执行记录</Btn>
    <Btn loading={starting} disabled={!canStart || !recovered || loading || active || (writeFlow && !force && !uncertain)}
      onClick={() => { if (canStart) void start(force); }}>
      {starting ? "正在提交…" : active ? "执行中…" : uncertain ? "同请求重试" : run ? "重新执行" : "开始执行"}
    </Btn>
  </>}>
    <div className="space-y-4 text-xs">
      <div className="rounded-lg bg-ink-50/60 px-3 py-2">
        <div className="font-medium text-ink-800">{target.title}</div>
        <div className="mt-2 flex flex-wrap items-center gap-2" role="status" aria-live="polite">
          <Tag t={label} c={run?.status === "failed" ? "red" : uncertain || error ? "amber" : active || starting ? "blue" : "gray"} dot={false} />
          <span className="text-ink-500">真实步骤与截图 · 关闭不取消 · 重开可恢复</span>
        </div>
      </div>
      {writeFlow && <label className="flex items-center gap-2 text-amber-700">
        <input type="checkbox" aria-label="允许本次真实写操作" checked={force} disabled={active || starting || loading || uncertain} onChange={e => setForce(e.target.checked)} />
        该用例包含真实写操作，确认本次下单/支付等操作后才能开始；每次重新执行需重新确认。
      </label>}
      {!canStart && <p className="text-ink-500">当前角色可查看执行过程；启动需项目开发者或管理员权限。</p>}
      {error && <p role="alert" className="rounded border border-line bg-amber-50 p-3 text-amber-700">{error}</p>}
      {(starting || uncertain || run) ? <RunProgress run={run} starting={starting} /> : <p className="leading-5 text-ink-500">
        {loading ? "正在检查同一用例是否已有运行…" : "点击“开始执行”后，这里会立即切换为过程视图。步骤状态来自后端回调；截图逐步显示，录屏在执行结束后可播放。"}
      </p>}
    </div>
  </Modal>;
}

function RunProgress({ run, starting }: { run: UiRunProcess | null; starting: boolean }) {
  const verdict = uiRunVerdict(run);
  const steps = run?.steps ?? [];
  const shots = run?.stepShots ?? [];
  const latest = shots[shots.length - 1];
  const result = run?.status === "completed" ? run.result : null;
  return <section className="space-y-3" aria-label="真实执行过程">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <span className="font-semibold">{uiRunLabel(run, starting)}</span>
      <span className="text-ink-500">实际完成 {run?.completed ?? 0}/{run?.total ?? 0} 步</span>
    </div>
    <div role="progressbar" aria-label="真实步骤完成进度" aria-valuemin={0} aria-valuemax={run?.total || 1} aria-valuenow={run?.completed ?? 0}
      className="h-2 overflow-hidden rounded-full bg-ink-100"><div className="h-full bg-brand-500 transition-all" style={{ width: `${uiRunProgress(run)}%` }} /></div>
    {run && <p className="break-all font-mono text-[10px] text-ink-500">任务 {run.jobId} · 运行 {run.runId}</p>}
    <div className="grid gap-3 md:grid-cols-2">
      <div className="max-h-80 space-y-1.5 overflow-auto rounded-lg border border-line p-2" aria-label="执行步骤">
        {!steps.length && <p className="p-3 text-ink-500">等待后端返回编译步骤，不生成模拟进度。</p>}
        {steps.map(step => { const state = uiStepLabel(step.status); return <div key={step.index} className="rounded border border-line p-2">
          <div className="flex items-start gap-2"><span className="shrink-0 font-mono text-ink-400">{step.index}</span><span className="min-w-0 flex-1 break-words">{step.raw}</span><Tag t={state.label} c={state.tone} dot={false} /></div>
          <div className="mt-1 flex justify-between text-[10px] text-ink-500"><span>{step.keyword}</span><span>{step.durationMs == null ? "—" : `${step.durationMs} ms`}</span></div>
          {step.detail && <p className={`mt-1 whitespace-pre-wrap break-words ${step.status === "failed" ? "text-red-600" : "text-ink-500"}`}>{step.detail}</p>}
        </div>; })}
      </div>
      <div className="rounded-lg border border-line p-2">
        <p className="mb-2 font-medium">最近真实截图{latest ? ` · 步骤 ${latest.index}` : ""}</p>
        {latest ? <img src={latest.url} alt={`步骤 ${latest.index} 的真实执行截图`} className="max-h-64 w-full rounded object-contain object-top" />
          : <div className="grid h-40 place-items-center bg-ink-50 px-3 text-center text-ink-500">尚无已落盘截图；浏览器完成步骤后显示。</div>}
        <p className="mt-2 text-[10px] text-ink-500">这是执行证据截图，不是实时视频直播。</p>
      </div>
    </div>
    {run?.error && <p role="alert" className="rounded border border-line p-3 text-red-600">{run.error}</p>}
    {result && <div className="flex flex-wrap items-center gap-2 rounded border border-line p-3">
      <Tag t={verdict.label} c={verdict.tone} dot={false} /><span>断言 {result.assertionsPassed}/{result.assertions}</span><span>{(result.durationMs / 1000).toFixed(1)} 秒</span>
      {result.finalUrl && <span className="w-full break-all text-ink-500">最终页面：{result.finalUrl}</span>}
      <span className="w-full text-[10px] text-ink-500">该结果来自此 UI 执行器，不等同于资产 Runtime 的独立验证结论。</span>
    </div>}
    {(shots.length > 0 || result?.videoUrl) && <details><summary className="cursor-pointer text-ink-500">全部执行证据 · {shots.length} 张截图{result?.videoUrl ? " · 录屏已保存" : ""}</summary>
      <div className="mt-2"><StepShotsGallery shots={shots} videoUrl={result?.videoUrl} steps={steps} /></div></details>}
    <div className="rounded-lg border border-line p-3">
      <p className="mb-2 font-medium">过程日志</p>
      <div role="log" aria-label="执行过程日志" className="max-h-32 space-y-1 overflow-auto whitespace-pre-wrap break-words bg-ink-50 p-2 font-mono text-[10px]">
        {run?.logs.length ? run.logs.map((line, i) => <div key={`${i}-${line}`}>{line}</div>) : "等待服务确认启动…"}
      </div>
    </div>
  </section>;
}
