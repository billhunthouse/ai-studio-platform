import { useState } from "react";
import { webuiApi } from "@/api/webui";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Tag, Textarea } from "@/components/ui";

/** 自然语言生成 UI 脚本：中文步骤 → IR → Playwright 脚本（LLM 优先，规则兜底） */
export function NlScriptModal({ open, onClose, onSaved }: {
  open: boolean;
  onClose: () => void;
  onSaved: () => void;
}) {
  const { toast } = useApp();
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [result, setResult] = useState<Awaited<ReturnType<typeof webuiApi.nlCompile>> | null>(null);

  const steps = text.split("\n").map((s) => s.trim()).filter(Boolean);

  const generate = async () => {
    if (!steps.length) { toast("请至少输入一条步骤"); return; }
    setBusy(true);
    try {
      setResult(await webuiApi.nlCompile({ title: title.trim() || "自然语言用例", steps }));
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    if (!result) return;
    setSaving(true);
    try {
      const saved = await webuiApi.createScript(title.trim() || "自然语言用例", result.script) as
        { scan?: { verdict: string; stats: { high: number; medium: number } } };
      const medium = saved?.scan?.stats?.medium ?? 0;
      toast(medium > 0
        ? `脚本已保存，但安全扫描有 ${medium} 条中危提示，请在脚本列表复核`
        : "脚本已保存到用例脚本列表（安全扫描通过）");
      onSaved();
      setResult(null);
      setText("");
      onClose();
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal open={open} title="自然语言生成 UI 脚本" width="max-w-3xl" onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn v="secondary" loading={busy} onClick={() => void generate()}>生成脚本</Btn>
        <Btn loading={saving} disabled={!result} onClick={() => void save()}>保存为脚本</Btn>
      </>}>
      <div className="space-y-3">
        <Field label="用例标题"><Input className="w-full" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="例如：手机号验证码登录" /></Field>
        <Field label="测试步骤（每行一条，用中文描述即可）"
          hint="如：打开 /login；在手机号输入框输入 13800000001；点击登录按钮；断言 页面显示 首页">
          <Textarea className="h-32 w-full font-mono text-[11px]" value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={"打开 /login\n在手机号输入框输入 13800000001\n输入 验证码 123456\n点击登录按钮\n断言 页面显示 首页"} />
        </Field>

        {result && (
          <div className="space-y-2">
            <div className="flex items-center gap-2 text-[11px]">
              <Tag t={result.engine === "llm" ? "LLM 翻译" : result.engine === "rules" ? "规则编译" : "无结果"}
                c={result.engine === "llm" ? "green" : "amber"} dot={false} />
              <span className="text-ink-500">{result.irSteps.length} 条步骤</span>
            </div>
            {result.warnings.length > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-2 text-[10px] leading-4 text-amber-700">
                {result.warnings.map((w, i) => <div key={i}>· {w}</div>)}
              </div>
            )}
            <div className="max-h-24 space-y-0.5 overflow-auto rounded-lg border border-line px-3 py-2">
              {result.irSteps.map((s, i) => (
                <div key={i} className="flex items-center gap-2 font-mono text-[10px]">
                  <span className="w-16 shrink-0 text-ink-400">{s.keyword}</span>
                  <span className="min-w-0 flex-1 truncate text-ink-600">{s.raw}</span>
                  <Tag t={s.confidence} c={s.confidence === "high" ? "green" : s.confidence === "medium" ? "amber" : "red"} dot={false} />
                </div>
              ))}
            </div>
            <pre className="max-h-64 overflow-auto rounded-lg bg-ink-900 p-3 font-mono text-[10px] leading-4 text-emerald-300">
              {result.script}
            </pre>
          </div>
        )}
        <div className="text-[10px] text-ink-400">
          生成走平台既有编译 → Playwright 执行链路；LLM 不可用时自动回退规则编译（规则编译覆盖常见中文句式）。
        </div>
      </div>
    </Modal>
  );
}
