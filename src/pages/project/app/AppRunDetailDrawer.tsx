import { useState } from "react";
import type { AppRun } from "@/api/app-types";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Card, Empty, Modal, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";
import { displayDuration, resultTone } from "./runUtils";

/** 执行证据详情：步骤明细、截图、视频、设备日志与证据包导出。用例抽屉与执行记录表共用。 */
export function AppRunDetailDrawer({ run, onClose, onRerun, onLive, busy }: {
  run: AppRun | null;
  onClose: () => void;
  onRerun: (run: AppRun) => void;
  onLive: (runId: string) => void;
  busy?: boolean;
}) {
  const { toast } = useApp();
  const [lightbox, setLightbox] = useState<{ url: string; caption: string } | null>(null);

  /** 截图与步骤的对应：优先用步骤自带的 screenshotUrl 精确匹配（逐步截图场景），
   *  早期执行没有该字段时回退到「第 N 张截图对应第 N 步」。 */
  const stepOfShot = (url: string, order: number) => {
    const steps = run?.steps ?? [];
    return steps.find((s) => s.screenshotUrl === url) ?? steps.find((s) => s.index === order);
  };

  const openShot = (url: string, order: number) => {
    const step = stepOfShot(url, order);
    setLightbox({ url, caption: step ? `步骤 ${step.index} · ${step.name}` : "步骤截图" });
  };
  const close = () => { setLightbox(null); onClose(); };

  if (!run) return null;

  return (
    <>
      <DetailDrawer
        open
        title={`执行详情 · ${run.flow}`}
        onClose={close}
        width="max-w-2xl"
        fields={[
          { label: "设备", value: run.device },
          { label: "结果", value: <Tag t={run.result} c={resultTone(run.result)} /> },
          { label: "类型", value: run.kind ?? "单条" },
          { label: "用例数", value: run.caseCount ?? 1 },
          { label: "通过率", value: run.passRate ?? "—" },
          { label: "执行人", value: run.operator ?? "—" },
          { label: "失败分类", value: run.failureCategory ?? "-" },
          { label: "执行适配器", value: run.evidence?.adapter ?? "-" },
          { label: "Root 模式", value: run.evidence?.root?.effective
            ? `已生效（${run.evidence.root.uid || "root"}${run.evidence.root.context ? ` · ${run.evidence.root.context}` : ""}）`
            : run.rootMode ? "已请求但未生效" : "未启用" },
          { label: "适配快照", value: run.evidence?.compatibility ? `${run.evidence.compatibility.os} · ${run.evidence.compatibility.resolution} · ${run.evidence.compatibility.network}` : "-" },
          { label: "执行时间", value: run.time || "—" },
          { label: "耗时", value: displayDuration(run.duration) },
        ]}
        footer={
          <div className="flex flex-wrap gap-2">
            {(run.status === "执行中" || run.status === "排队中") && (
              <Btn v="ghost" onClick={() => { close(); onLive(run.id); }}>查看实时进度</Btn>
            )}
            <Btn v="ghost" onClick={() => {
              downloadText(`${run.id}.json`, JSON.stringify(run, null, 2), "application/json");
              toast("完整证据包已导出");
            }}>导出证据包</Btn>
            <Btn v="ghost" onClick={() => toast("缺陷草稿已创建，请到「任务与报告 → 缺陷管理」完善")}>生成缺陷</Btn>
            <Btn loading={busy} onClick={() => onRerun(run)}>重跑失败步骤</Btn>
          </div>
        }
      >
        <div className="space-y-5 text-xs">
          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-ink-500">执行步骤</span>
              <span className="text-[10px] text-ink-400">{run.steps?.length ?? 0} 步 · 按序留存</span>
            </div>
            {run.steps?.length ? (
              <div className="overflow-hidden rounded-lg border border-line">
                {run.steps.map((s) => {
                  const failed = s.status === "失败";
                  return (
                    <div key={s.index} className="border-b border-line/60 px-2.5 py-2 last:border-0">
                      <div className="flex items-center gap-2">
                        <span className="w-5 font-mono text-ink-400">{s.index}</span>
                        <span className="min-w-0 flex-1 truncate text-ink-700">{s.name}</span>
                        <span className="font-mono text-[10px] text-ink-400">{s.duration}</span>
                        {(s.attempts ?? 1) > 1 && <Tag t={`重试 ${s.attempts} 次`} c="amber" dot={false} />}
                        <Tag t={s.status} c={s.status === "通过" ? "green" : failed ? "red" : "gray"} />
                      </div>
                      {(s.locator || s.assertion) && <div className="mt-1 pl-7 font-mono text-[10px] text-ink-500">{s.locator ?? s.assertion}</div>}
                      {s.note && <div className="mt-1 pl-7 text-[11px] text-amber-700">{s.note}</div>}
                      {s.baseline && !s.baseline.skipped && !s.baseline.error && (
                        <div className="mt-1 pl-7 text-[10px] text-ink-500">
                          视觉基线：差异 {s.baseline.diffPercent ?? 0}% / 容差 {s.baseline.allowedPercent ?? 0}%
                          {s.baseline.diffUrl && (
                            <a href={s.baseline.diffUrl} target="_blank" rel="noreferrer" className="ml-2 text-brand-600">差异图</a>
                          )}
                        </div>
                      )}
                      {failed && s.logUrl && (
                        <div className="mt-1 pl-7 text-[10px] text-brand-600">
                          <a href={s.logUrl} target="_blank" rel="noreferrer">日志</a>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            ) : (
              <Empty text="历史记录未留存步骤明细" />
            )}
          </div>

          <div>
            <div className="mb-2 flex items-center justify-between">
              <span className="text-ink-500">步骤截图（{run.evidence?.screenshots?.length ?? 0} 张）</span>
              <span className="text-[10px] text-ink-400">点击可放大</span>
            </div>
            {run.evidence?.screenshots?.length ? (
              <div className="grid grid-cols-2 gap-2">
                {run.evidence.screenshots.map((url, i) => {
                  const order = i + 1;
                  const step = stepOfShot(url, order);
                  return (
                    <button key={url} type="button" onClick={() => openShot(url, order)}
                      className="overflow-hidden rounded-lg border border-line text-left">
                      <img src={url} alt={`步骤 ${step?.index ?? order}`} className="h-40 w-full bg-ink-50 object-contain" />
                      <div className="truncate px-2 py-1 text-[10px] text-ink-500">
                        步骤 {step?.index ?? order} · {step?.name ?? "截图"}
                        {step?.type === "design_check" && (
                          <span className="ml-1 text-amber-600">（未执行，图为设备当前画面）</span>
                        )}
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : (
              <Empty text="本次执行没有留存步骤截图" />
            )}
          </div>

          <div>
            <div className="mb-2 text-ink-500">执行视频</div>
            {run.evidence?.videoUrl || run.evidence?.video ? (
              <video src={run.evidence.videoUrl ?? run.evidence.video} controls preload="metadata"
                className="mx-auto block max-h-[360px] w-auto max-w-full rounded-lg border border-line bg-ink-950 object-contain" />
            ) : (
              <div className="rounded-lg border border-dashed border-line px-3 py-6 text-center text-[11px] text-ink-400">
                <div>本次执行未录制视频</div>
                {(run.evidence?.videoNote || run.evidence?.note) && (
                  <div className="mt-1 text-[10px]">{run.evidence?.videoNote || run.evidence?.note}</div>
                )}
              </div>
            )}
          </div>

          {(run.evidence?.root?.requested || run.rootMode) && (
            <div>
              <div className="mb-2 text-ink-500">Root 模式证据</div>
              {run.evidence?.root?.effective ? (
                <div className="space-y-2 rounded-lg border border-line p-3">
                  <div className="flex flex-wrap items-center gap-2 text-[11px]">
                    <Tag t="已生效" c="green" dot={false} />
                    <span className="font-mono text-ink-600">{run.evidence.root.uid || "uid=0(root)"}</span>
                    <span className="text-ink-400">{run.evidence.root.context}</span>
                    {run.evidence.root.tcpdump && <Tag t="tcpdump 可用" c="blue" dot={false} />}
                  </div>
                  {(run.evidence.root.preflight?.length ?? 0) > 0 && (
                    <div className="text-[11px] text-ink-600">
                      预检 {run.evidence.root.preflight!.filter((a) => a.ok).length}/{run.evidence.root.preflight!.length} 项成功
                      <div className="mt-1 flex flex-wrap gap-1">
                        {run.evidence.root.preflight!.map((a) => (
                          <Tag key={a.action} t={a.ok ? a.action : `${a.action}（失败）`} c={a.ok ? "green" : "amber"} dot={false} />
                        ))}
                      </div>
                    </div>
                  )}
                  <div className="flex flex-wrap gap-3 text-[11px]">
                    {run.evidence.root.appData && (
                      <a href={run.evidence.root.appData} target="_blank" rel="noreferrer" className="text-brand-600">应用数据清单</a>
                    )}
                    {run.evidence.network?.pcapUrl && (
                      <a href={run.evidence.network.pcapUrl} target="_blank" rel="noreferrer" className="text-brand-600">网络抓包 pcap</a>
                    )}
                    {!run.evidence.network?.pcapUrl && run.evidence.network?.note && (
                      <span className="text-ink-400">抓包：{run.evidence.network.note}</span>
                    )}
                  </div>
                </div>
              ) : (
                <div className="rounded-lg border border-dashed border-line px-3 py-3 text-[11px] text-ink-400">
                  已请求 Root 模式但未生效{run.evidence?.root?.reason ? `：${run.evidence.root.reason}` : ""}
                </div>
              )}
            </div>
          )}

          {(run.result === "失败" || run.steps?.some((s) => s.status === "失败")) && run.evidence?.deviceLog && (
            <div>
              <div className="mb-2 text-ink-500">设备日志</div>
              <a href={run.evidence.deviceLog} target="_blank" rel="noreferrer"
                className="text-[11px] text-brand-600">查看失败时的 logcat 日志</a>
            </div>
          )}
        </div>
      </DetailDrawer>

      <Modal open={!!lightbox} title={lightbox?.caption ?? "步骤截图"} width="max-w-5xl" onClose={() => setLightbox(null)}
        footer={<Btn v="ghost" onClick={() => setLightbox(null)}>关闭</Btn>}>
        {lightbox && <img src={lightbox.url} alt={lightbox.caption}
          className="mx-auto block max-h-[60vh] w-auto max-w-full rounded-lg border border-line object-contain" />}
      </Modal>
    </>
  );
}

/** 加载失败时的兜底卡片，保持与抽屉同级的中文文案。 */
export function AppRunError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <Card title="执行记录">
      <Empty text={`执行记录加载失败：${message}`} action={<Btn onClick={onRetry}>重试</Btn>} />
    </Card>
  );
}
