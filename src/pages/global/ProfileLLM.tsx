import { useEffect, useState } from "react";
import { profileApi } from "@/api";
import type { UserLLMConfig } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Tag } from "@/components/ui";

const PRESETS: { label: string; baseUrl: string; model: string }[] = [
  { label: "DeepSeek", baseUrl: "https://api.deepseek.com", model: "deepseek-flash" },
  { label: "OpenAI", baseUrl: "https://api.openai.com/v1", model: "gpt-4o-mini" },
];

export function ProfileLLM() {
  const [config, setConfig] = useState<UserLLMConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [model, setModel] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [saving, setSaving] = useState(false);
  const { toast } = useApp();

  const load = async () => {
    try {
      const res = await profileApi.llmConfig();
      setConfig(res);
      setModel(res.model || "");
      setBaseUrl(res.baseUrl || "");
    } catch {
      // 未配置时后端仍返回默认结构，这里兜底
      setConfig({ configured: false, model: "", baseUrl: "", apiKeyMasked: "", hasApiKey: false });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => { load(); }, []);

  const applyPreset = (p: (typeof PRESETS)[number]) => {
    setBaseUrl(p.baseUrl);
    setModel(p.model);
  };

  const save = async () => {
    if (!model.trim() && !apiKey.trim() && !baseUrl.trim()) {
      toast("请至少填写模型名或 API Key");
      return;
    }
    setSaving(true);
    try {
      const patch: { model?: string; baseUrl?: string; apiKey?: string } = {};
      if (model.trim()) patch.model = model.trim();
      if (baseUrl.trim()) patch.baseUrl = baseUrl.trim();
      if (apiKey.trim()) patch.apiKey = apiKey.trim();
      const res = await profileApi.saveLLMConfig(patch);
      setConfig(res);
      setApiKey("");
      setModel(res.model || "");
      setBaseUrl(res.baseUrl || "");
      toast("模型配置已保存");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const clearKey = async () => {
    if (!window.confirm("确定清除已保存的 API Key？清除后 AI 功能将无法调用，需重新填写。")) return;
    try {
      const res = await profileApi.saveLLMConfig({ apiKey: "" });
      setConfig(res);
      setApiKey("");
      toast("API Key 已清除");
    } catch (e) {
      toast(e instanceof Error ? e.message : "清除失败");
    }
  };

  return (
    <div className="grid grid-cols-1 gap-4 max-w-3xl">
      <Card title="模型配置">
        <div className="text-[11px] text-ink-500 mb-4 leading-relaxed">
          配置你自己的模型与 API Key，用于需求拆分、用例生成、需求质量评估等 AI 能力。
          该配置<strong className="text-ink-700">仅对你自己生效</strong>，不会与其他成员共享，也不会被其他成员使用你的 Key。
          API Key 加密存储，界面只展示脱敏后的部分字符。
        </div>

        <div className="space-y-4">
          <Field label="模型名称" hint="填写你所使用的模型标识，例如 deepseek-flash、gpt-4o-mini">
            <Input className="w-full" value={model} onChange={(e) => setModel(e.target.value)} placeholder="例如：deepseek-flash" />
          </Field>

          <Field label="接口地址（Base URL）" hint="留空则使用平台默认地址；仅当你的模型服务商需要自定义地址时填写">
            <Input className="w-full" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} placeholder="例如：https://api.deepseek.com" />
          </Field>

          <Field
            label="API Key"
            hint={config?.hasApiKey ? `当前已保存：${config.apiKeyMasked}` : "首次填写你的 API Key；留空表示不修改"}
          >
            <Input type="password" className="w-full" value={apiKey} onChange={(e) => setApiKey(e.target.value)} placeholder={config?.hasApiKey ? "留空保持不变，输入新值则覆盖" : "sk-..."} autoComplete="off" />
          </Field>

          <div className="flex items-center gap-2 flex-wrap">
            <span className="text-[11px] text-ink-500">快捷填充：</span>
            {PRESETS.map((p) => (
              <Btn key={p.label} v="ghost" size="sm" onClick={() => applyPreset(p)}>{p.label}</Btn>
            ))}
          </div>

          <div className="flex items-center gap-3 pt-1">
            <Btn onClick={save} loading={saving}>保存配置</Btn>
            {config?.hasApiKey && <Btn v="danger" onClick={clearKey}>清除 API Key</Btn>}
            <Tag t={config?.configured ? "已配置" : "未配置"} c={config?.configured ? "green" : "amber"} />
            {config?.hasGlobalFallback && (
              <Tag t="存在管理员全局配置" c="blue" />
            )}
          </div>
        </div>
      </Card>
    </div>
  );
}
