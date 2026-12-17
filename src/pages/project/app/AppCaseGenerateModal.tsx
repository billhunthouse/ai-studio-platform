import { useEffect, useState } from "react";
import { appAutoApi, testcasesApi } from "@/api";
import type { AppGeneratePreview, AppIrKeyword, FlowNode } from "@/api/app-types";
import type { TestCase } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Empty, Field, Modal, Select, Tag } from "@/components/ui";

const TYPE_BY_KEYWORD: Record<AppIrKeyword, string> = {
  launch: "启动 App",
  click: "点击",
  input: "输入",
  swipe: "滑动",
  wait: "等待",
  image: "图像识别",
  assert: "断言",
  assert_not_visible: "断言不存在",
  screenshot: "截图",
  design_check: "人工核对",
  shell: "Shell 命令",
};

const CONF_TONE = { high: "green", medium: "amber", low: "red" } as const;

const toFlowNode = (step: AppGeneratePreview["irSteps"][number]): FlowNode => {
  const params = { ...step.args };
  const type = TYPE_BY_KEYWORD[step.keyword];
  const strategy = params.locatorStrategy;
  return {
    id: `F-G-${Date.now()}-${step.index}`,
    type,
    label: step.raw || type,
    config: Object.entries(params).map(([k, v]) => `${k}=${v}`).join(", "),
    params,
    locatorStrategy: strategy === "语义定位" || strategy === "图像识别" || strategy === "坐标"
      ? strategy
      : undefined,
    assertionLayer: step.keyword === "assert" ? "UI" : undefined,
    timeoutMs: step.keyword === "wait" ? Number(params.ms ?? 1000) + 2000 : 3000,
    retry: step.keyword === "wait" ? 0 : 1,
    confidence: step.confidence,
    note: step.note,
  };
};

/** 从功能用例一键生成 App 自动化草稿：预览 App IR + Maestro 脚本，人工确认后写入 UI Flow。 */
export function AppCaseGenerateModal({ onClose, onConfirm }: {
  onClose: () => void;
  onConfirm: (nodes: FlowNode[], title: string, caseId: string) => void;
}) {
  const { toast } = useApp();
  const { data: cases, loading } = useAsync(
    () => testcasesApi.list().catch(() => []), [], [] as TestCase[],
  );
  // App 项目的用例可能标为 app 或 functional，两类都能生成 App IR / 脚本草稿
  const options = cases
    .filter((c) => c.caseType === "app" || c.caseType === "functional" || (!c.caseType && !c.relatedApi))
    .map((c) => `${c.id} · ${c.title}`);
  const [chosen, setChosen] = useState("");
  const [preview, setPreview] = useState<AppGeneratePreview | null>(null);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!chosen && options.length) setChosen(options[0]);
  }, [options, chosen]);

  const selected = cases.find((c) => `${c.id} · ${c.title}` === chosen);

  const generate = async () => {
    if (!selected) { toast("请先选择一条功能用例"); return; }
    setBusy(true);
    try {
      setPreview(await appAutoApi.generatePreview({
        caseId: selected.id,
        title: selected.title,
        steps: selected.steps ?? [],
        precondition: selected.precondition,
        expected: selected.expected,
      }));
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setBusy(false);
    }
  };

  /** 阶段 B：同一份草稿可编译并存入用例库，仍保留人工确认闸门。 */
  const saveToLibrary = async () => {
    if (!preview) return;
    setSaving(true);
    try {
      const created = await appAutoApi.saveCase({
        title: preview.title,
        irSteps: preview.irSteps,
        sourceCaseId: preview.caseId,
        note: "生成草稿，需复核后确认",
      });
      toast(`已保存为用例库草稿：${created.id}；可在「自动化用例」页确认执行，证据见同页下方的执行记录`);
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const confirm = () => {
    if (!preview) return;
    const nodes = preview.irSteps.map(toFlowNode);
    if (!nodes.length) { toast("没有可入库的步骤"); return; }
    onConfirm(nodes, preview.title, preview.caseId ?? "");
    onClose();
  };

  return (
    <Modal open title="从功能用例生成 App 自动化草稿" width="max-w-4xl" onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn v="secondary" loading={busy} disabled={!selected} onClick={() => void generate()}>生成草稿</Btn>
        <Btn v="secondary" loading={saving} disabled={!preview} onClick={() => void saveToLibrary()}>保存用例库</Btn>
        <Btn disabled={!preview} onClick={confirm}>确认入库</Btn>
      </>}>
      <div className="space-y-3">
        <Field label="功能用例" hint="生成 App IR + Appium 脚本草稿：「确认入库」追加到 UI Flow 画布，「保存用例库」写入自动化用例；均需人工复核，不直接执行">
          {loading ? (
            <div className="text-xs text-ink-400">正在加载用例…</div>
          ) : options.length ? (
            <Select className="w-full" opts={options} value={chosen}
              onChange={(e) => { setChosen(e.target.value); setPreview(null); }} />
          ) : (
            <Empty text="暂无功能用例，请先在用例管理中新建或从需求生成" />
          )}
        </Field>

        {selected && (
          <div className="rounded-lg border border-line bg-ink-50/60 px-3 py-2 text-[11px] leading-5 text-ink-600">
            <div><span className="text-ink-400">前置：</span>{selected.precondition || "无"}</div>
            <div><span className="text-ink-400">步骤：</span>{selected.steps?.length ?? 0} 条　
              <span className="text-ink-400">预期：</span>{selected.expected || "无"}</div>
          </div>
        )}

        {preview && (
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-[11px]">
              <Tag t={preview.engine === "llm" ? "LLM 翻译" : preview.engine === "rules" ? "规则编译" : "无结果"}
                c={preview.engine === "llm" ? "green" : "amber"} dot={false} />
              <span className="text-ink-500">{preview.irSteps.length} 条 App IR 步骤</span>
              <span className="text-ink-400">· 脚本框架 Appium（图像步骤需人工替换）</span>
            </div>

            {preview.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[10px] leading-4 text-amber-700">
                {preview.warnings.map((w, i) => <div key={i}>· {w}</div>)}
              </div>
            )}

            <div className="max-h-52 space-y-1 overflow-auto rounded-lg border border-line px-3 py-2">
              {preview.irSteps.map((s) => (
                <div key={s.index} className="flex items-center gap-2 text-[11px]">
                  <span className="w-6 shrink-0 text-right font-mono text-ink-400">{s.index}</span>
                  <Tag t={s.keyword} c="blue" dot={false} />
                  <span className="min-w-0 flex-1 truncate text-ink-700" title={s.raw}>{s.raw}</span>
                  {s.note && <span className="shrink-0 text-amber-600" title={s.note}>需核对</span>}
                  <Tag t={s.confidence} c={CONF_TONE[s.confidence]} dot={false} />
                </div>
              ))}
            </div>

            <div>
              <div className="mb-1 text-[11px] font-medium text-ink-600">Appium 脚本草稿（每步留存截图与页面层级）</div>
              <pre className="max-h-48 overflow-auto rounded-lg bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
                {preview.script}
              </pre>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}
