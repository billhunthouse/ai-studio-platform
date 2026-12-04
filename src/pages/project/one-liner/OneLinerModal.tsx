import { useState } from "react";
import { oneLinerApi } from "@/api";
import type { OneLinerCase, OneLinerIrStep, OneLinerPlan, OneLinerTarget } from "@/api";
import { useApp } from "@/store/app";
import { Btn, Empty, Field, Input, Modal, Select, Switch, Tag, Textarea } from "@/components/ui";
import { collectContext } from "./context";
import { OneLinerDraftList } from "./OneLinerDraftList";

const TARGET_OPTS = ["App 自动化（Maestro）", "WebUI 自动化（Playwright）"];
const toKey = (label: string): OneLinerTarget => label.startsWith("WebUI") ? "webui" : "app";
const toLabel = (key: OneLinerTarget) => key === "webui" ? TARGET_OPTS[1] : TARGET_OPTS[0];
const scanTone = (v: string) => v === "passed" ? "green" : v === "warned" ? "amber" : "red";

function IrTable({ steps }: { steps: OneLinerIrStep[] }) {
  return <div className="space-y-1">
    {steps.map((s) => <div key={s.index} className="flex gap-2 text-[10px] leading-4 text-ink-600">
      <span className="font-mono text-ink-400">{s.index}</span>
      <Tag t={s.keyword} c={s.keyword === "design_check" ? "red" : "blue"} dot={false} />
      <span className="min-w-0 flex-1 truncate" title={s.raw}>{s.raw || Object.entries(s.args).map(([k, v]) => `${k}=${v}`).join(", ")}</span>
      {s.confidence === "low" && <span className="shrink-0 text-rose-600">需核对</span>}
    </div>)}
  </div>;
}

/** 跨端一句话生成：输入 → 多条用例预览 → 勾选保存草稿 → 草稿箱人工确认发布。 */
export function OneLinerModal({ defaultTarget, onClose, onPublished }: {
  defaultTarget: OneLinerTarget;
  onClose: () => void;
  onPublished: (target: string) => void;
}) {
  const { toast } = useApp();
  const [tab, setTab] = useState<"generate" | "drafts">("generate");
  const [target, setTarget] = useState<OneLinerTarget>(defaultTarget);
  const [sentence, setSentence] = useState("");
  const [packageName, setPackageName] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [useContext, setUseContext] = useState(false);
  const [contextText, setContextText] = useState("");
  const [plan, setPlan] = useState<OneLinerPlan | null>(null);
  const [picked, setPicked] = useState<Set<number>>(new Set());
  const [expanded, setExpanded] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  const generate = async () => {
    if (!sentence.trim()) { toast("请输入一句话测试需求"); return; }
    setBusy(true);
    try {
      let ctx = "";
      if (useContext) {
        ctx = await collectContext(target);
        setContextText(ctx);
        if (!ctx) toast("未采集到定位候选，将仅依据需求文字生成");
      }
      const r = await oneLinerApi.plan({
        sentence: sentence.trim(), target, useContext: useContext && !!ctx,
        contextText: useContext ? ctx : "", packageName, baseUrl,
      });
      setPlan(r);
      setPicked(new Set(r.cases.map((_, i) => i)));
      setExpanded(new Set());
      setTab("generate");
      if (r.engine === "rules") toast("LLM 不可用，已回退规则编译（仅 1 条待补全草稿）");
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally { setBusy(false); }
  };

  const save = async () => {
    if (!plan || !picked.size) { toast("请先生成并勾选至少一条用例"); return; }
    setSaving(true);
    try {
      const r = await oneLinerApi.save({
        sentence: sentence.trim(), target, contextUsed: plan.contextUsed,
        packageName, baseUrl, cases: plan.cases.filter((_, i) => picked.has(i)),
      });
      if (r.skipped.length) toast(`${r.skipped.length} 条被跳过：${r.skipped[0].reason}`);
      toast(`已保存 ${r.count} 条草稿，请在「草稿箱」逐条人工确认后发布`);
      setRefreshKey((n) => n + 1);
      setTab("drafts");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally { setSaving(false); }
  };

  const toggle = (set: Set<number>, setter: (s: Set<number>) => void, i: number) => {
    const next = new Set(set);
    if (next.has(i)) next.delete(i); else next.add(i);
    setter(next);
  };

  const cases: OneLinerCase[] = plan?.cases ?? [];

  return <Modal open title="一句话生成自动化用例" width="max-w-3xl" onClose={onClose}
    footer={<>
      <Btn v="ghost" onClick={onClose}>关闭</Btn>
      {tab === "generate" && <>
        <Btn v="secondary" loading={busy} onClick={() => void generate()}>生成预览</Btn>
        <Btn loading={saving} disabled={!plan || !picked.size} onClick={() => void save()}>
          保存为草稿{picked.size ? ` (${picked.size})` : ""}
        </Btn>
      </>}
    </>}>
    <div className="mb-4 flex gap-1 border-b border-line pb-2">
      <Btn v={tab === "generate" ? "primary" : "ghost"} size="sm" onClick={() => setTab("generate")}>生成</Btn>
      <Btn v={tab === "drafts" ? "primary" : "ghost"} size="sm" onClick={() => { setTab("drafts"); setRefreshKey((n) => n + 1); }}>
        草稿箱
      </Btn>
    </div>

    {tab === "drafts"
      ? <OneLinerDraftList refreshKey={refreshKey} onPublished={onPublished} />
      : <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="生成目标" hint="编排层端无关；各端使用自己的 IR 词表与编译器">
            <Select opts={TARGET_OPTS} value={toLabel(target)} onChange={(e) => {
              setTarget(toKey(e.target.value));
              setPlan(null);
            }} />
          </Field>
          <Field label={target === "app" ? "被测 App 包名" : "被测站点根地址"}
            hint={target === "app" ? "留空则由模型从需求推断" : "留空则复用项目已配置的被测环境"}>
            <Input value={target === "app" ? packageName : baseUrl}
              placeholder={target === "app" ? "com.android.settings" : "http://127.0.0.1:8086"}
              onChange={(e) => target === "app" ? setPackageName(e.target.value) : setBaseUrl(e.target.value)} />
          </Field>
        </div>

        <Field label="一句话测试需求" hint={`最多 ${plan?.limit ?? 8} 条用例，覆盖正向／边界／异常／权限；生成物一律为草稿，不自动执行`}>
          <Textarea rows={3} value={sentence} placeholder="例如：打开设置，查看显示设置项，断言 Settings 可见"
            onChange={(e) => setSentence(e.target.value)} />
        </Field>

        <div className="rounded-lg border border-line bg-ink-50 p-3">
          <div className="flex items-center gap-2">
            <Switch checked={useContext} onChange={setUseContext} label="使用定位上下文" />
            <span className="text-[12px] font-medium text-ink-700">使用定位上下文</span>
            <Tag t="默认关闭" c="gray" dot={false} />
          </div>
          <div className="mt-1.5 text-[11px] leading-5 text-ink-500">
            勾选后仅采集{target === "app" ? "在线 Maestro 设备的控件树（resource-id / text，≤40 条）" : "项目已登记的页面路径与名称（≤40 条）"}，
            作为定位候选随文本发给模型；不外发截图、不上传 DOM。关闭时只允许模型使用需求文字里出现的界面文本。
          </div>
          {useContext && contextText &&
            <pre className="mt-2 max-h-24 overflow-auto rounded bg-white p-2 font-mono text-[10px] leading-4 text-ink-600">{contextText}</pre>}
        </div>

        {plan && <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-500">
            <Tag t={plan.targetLabel} c="blue" dot={false} />
            <Tag t={plan.engine === "llm" ? "模型规划" : "规则回退"} c={plan.engine === "llm" ? "green" : "amber"} dot={false} />
            <span>生成 {cases.length} 条 · 已勾选 {picked.size} 条</span>
            {plan.contextUsed && <span>上下文 {plan.contextLines} 行</span>}
          </div>
          {plan.warnings.map((w, i) =>
            <div key={i} className="rounded bg-amber-50 px-2 py-1.5 text-[11px] leading-4 text-amber-800">{w}</div>)}
        </div>}

        {!plan ? <Empty text="输入一句话后点「生成预览」；不会落库、不会执行" /> : (
          <div className="space-y-2">
            {cases.map((c, i) => <div key={i} className={`rounded-lg border p-3 ${picked.has(i) ? "border-brand-300 bg-brand-50/40" : "border-line"}`}>
              <div className="flex items-start gap-2">
                <input type="checkbox" className="mt-0.5" checked={picked.has(i)}
                  onChange={() => toggle(picked, setPicked, i)} aria-label={`选择 ${c.title}`} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="truncate text-[12px] font-medium text-ink-800" title={c.title}>{c.title}</span>
                    <Tag t={c.priority} c={c.priority === "P0" ? "red" : c.priority === "P1" ? "amber" : "blue"} dot={false} />
                    <Tag t={c.framework} c="gray" dot={false} />
                    <Tag t={c.scan?.verdict || "passed"} c={scanTone(c.scan?.verdict || "passed")} dot={false} />
                    {c.needsReview && <Tag t="需人工核对" c="red" dot={false} />}
                  </div>
                  <div className="mt-1 text-[10px] text-ink-400">
                    {c.designMethod} · {c.irSteps.length} 步 · {c.warnings.length} 条提示
                  </div>
                </div>
                <Btn v="text" size="sm" onClick={() => toggle(expanded, setExpanded, i)}>
                  {expanded.has(i) ? "收起" : "展开 IR / 脚本"}
                </Btn>
              </div>
              {c.warnings.length > 0 &&
                <div className="mt-2 pl-5 text-[10px] leading-4 text-amber-700">{c.warnings.join("；")}</div>}
              {expanded.has(i) && <div className="mt-3 space-y-2 pl-5">
                <div className="text-[10px] font-medium text-ink-600">关键字 IR</div>
                <IrTable steps={c.irSteps} />
                <div className="text-[10px] font-medium text-ink-600">{c.framework} 脚本</div>
                <pre className="max-h-56 overflow-auto rounded-lg bg-ink-900 p-2.5 font-mono text-[10px] leading-4 text-emerald-300">{c.script}</pre>
              </div>}
            </div>)}
          </div>
        )}
      </div>}
  </Modal>;
}
