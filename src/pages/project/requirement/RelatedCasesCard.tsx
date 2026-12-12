import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { testcasesApi } from "@/api";
import type { AgentCasePreview } from "@/api/testcases";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Icon, Modal, Tag } from "@/components/ui";

/** 关联测试用例：列表 + 生成/补充生成入口（先 dry-run 预览去重，再人工确认） */
export function RelatedCasesCard({
  requirementId,
  requirementScope = "current",
  cases,
  onGenerated,
}: {
    requirementId: string;
    requirementScope?: "current" | "descendants";
    cases: TestCase[];
  onGenerated: () => void;
}) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [running, setRunning] = useState(false);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [preview, setPreview] = useState<AgentCasePreview | null>(null);
  const [includeTitles, setIncludeTitles] = useState<string[]>([]);

  const hasExisting = cases.length > 0;

  const openConfirm = async () => {
    setConfirmOpen(true);
    setPreview(null);
    setIncludeTitles([]);
    setPreviewLoading(true);
    try {
      setPreview(await testcasesApi.agentPreview(requirementId));
    } catch (e) {
      toast(e instanceof Error ? e.message : "去重预览失败");
    } finally {
      setPreviewLoading(false);
    }
  };

  /** 确认后生成：草稿进入待评审，人工评审后入库 */
  const generate = async () => {
    setRunning(true);
    try {
      const r = await testcasesApi.agentGenerate({ requirementId, includeTitles });
      setConfirmOpen(false);
      onGenerated();
      toast(r.message || "用例草稿已生成，请到「用例评审」确认后入库");
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setRunning(false);
    }
  };

  const toggleInclude = (title: string) => {
    setIncludeTitles((prev) => prev.includes(title) ? prev.filter((t) => t !== title) : [...prev, title]);
  };

  return (
    <Card className="h-fit" title="关联测试用例"
      extra={<span className="text-[10px] text-ink-400">{cases.length} 条</span>}>
      {hasExisting ? (
        <div className="max-h-32 space-y-0.5 overflow-auto">
          {cases.map((c) => (
            <button key={c.id} onClick={() => navigate(`/project/${projectId}/testcases?requirement=${encodeURIComponent(requirementId)}&requirementScope=${requirementScope}&case=${encodeURIComponent(c.id)}`)}
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[11px] hover:bg-ink-50">
              <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
              <span className="min-w-0 flex-1 truncate text-ink-600">{c.title}</span>
              <Tag t={c.type} c={c.type === "异常" ? "red" : "blue"} dot={false} />
            </button>
          ))}
        </div>
      ) : (
        <div className="rounded-lg border border-amber-200 bg-amber-50/40 px-2.5 py-2 text-[10px] leading-4 text-amber-700">
          暂无用例。可点击下方按钮生成用例草稿，评审确认后入库。
        </div>
      )}
      <Btn size="sm" className="mt-2 w-full" onClick={() => void openConfirm()}>
        <Icon name="sparkles" size={13} />
        {hasExisting ? "补充生成" : "生成测试用例"}
      </Btn>

      <Modal open={confirmOpen} title={hasExisting ? "补充生成 · 去重预览" : "生成测试用例"}
        onClose={() => setConfirmOpen(false)} width="max-w-lg"
        footer={<>
          <Btn v="ghost" onClick={() => setConfirmOpen(false)}>取消</Btn>
          <Btn loading={running || previewLoading} disabled={previewLoading || !!preview?.suspectCount && !preview.newCount && !includeTitles.length}
            onClick={() => void generate()}>确认生成</Btn>
        </>}>
        <div className="space-y-3 text-xs leading-5 text-ink-600">
          {previewLoading || !preview ? (
            <p>正在基于 PRD、接口契约与已有用例做去重预览…</p>
          ) : (
            <>
              <div className="grid grid-cols-4 gap-2">
                {[
                  { label: "候选", value: preview.candidateCount, color: "text-ink-800" },
                  { label: "新增", value: preview.newCount, color: "text-emerald-700" },
                  { label: "标题重复跳过", value: preview.exactSkipped.length, color: "text-ink-500" },
                  { label: "疑似重复", value: preview.suspectCount, color: "text-amber-700" },
                ].map((x) => (
                  <div key={x.label} className="rounded-lg border border-line bg-ink-50/40 px-2 py-2 text-center">
                    <div className={`text-[16px] font-semibold tabular-nums ${x.color}`}>{x.value}</div>
                    <div className="text-[10px] text-ink-500">{x.label}</div>
                  </div>
                ))}
              </div>
              <div className="rounded-lg border border-line bg-ink-50/40 px-2.5 py-2 text-[10px] leading-4 text-ink-600">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <span>Skill：测试用例设计器 v{preview.skillVersion || "—"}</span>
                  <span>来源等级：{preview.sourceLevel || "—"}</span>
                  <span>质量自检：{preview.qualityScore ?? "—"}/100</span>
                  <span>
                    自动化：A {preview.automationSummary?.A ?? 0} · B {preview.automationSummary?.B ?? 0} · C {preview.automationSummary?.C ?? 0} · D {preview.automationSummary?.D ?? 0}
                  </span>
                </div>
                {preview.degraded && (
                  <div className="mt-1 text-amber-700">材料不完整，已使用规则模式生成（L1），请人工复核。</div>
                )}
                {!!preview.pendingQuestions?.length && (
                  <div className="mt-1 text-ink-500">
                    待确认：{preview.pendingQuestions.slice(0, 2).join("；")}
                    {preview.pendingQuestions.length > 2 ? ` 等 ${preview.pendingQuestions.length} 项` : ""}
                  </div>
                )}
              </div>
              <p className="text-[11px] text-ink-500">
                标题完全一致的用例会自动跳过；疑似重复默认跳过，勾选后才一并生成。生成结果仍为草稿，需评审确认后入库。
              </p>
              {preview.exactSkipped.length > 0 && (
                <div className="rounded-lg border border-line px-3 py-2">
                  <div className="mb-1 text-[11px] font-semibold text-ink-700">标题重复（{preview.exactSkipped.length}）</div>
                  <div className="max-h-16 space-y-0.5 overflow-auto text-[10px] text-ink-500">
                    {preview.exactSkipped.map((title) => <div key={title} className="truncate" title={title}>· {title}</div>)}
                  </div>
                </div>
              )}
              {preview.suspectCount > 0 && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/30 px-3 py-2">
                  <div className="mb-1 text-[11px] font-semibold text-amber-800">疑似重复（{preview.suspectCount}）</div>
                  <div className="max-h-40 space-y-1 overflow-auto">
                    {preview.suspects.map((s) => (
                      <label key={s.title} className="flex items-start gap-2 rounded bg-white/70 px-2 py-1.5 text-[10px] leading-4">
                        <input type="checkbox" checked={includeTitles.includes(s.title)} onChange={() => toggleInclude(s.title)} />
                        <span className="min-w-0 flex-1">
                          <span className="block text-ink-700">新：{s.title}</span>
                          <span className="block text-ink-500">旧：{s.existingTitle}（相似度 {s.score.toFixed(2)}）</span>
                        </span>
                        <span className="shrink-0 text-amber-700">仍生成</span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
            </>
          )}
        </div>
      </Modal>
    </Card>
  );
}
