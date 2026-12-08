import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { aiApi, knowledgeApi, profileApi } from "@/api";
import type { ChatConfig, ChatMessage, Conversation, KnowledgeBase, UserLLMConfig } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useConfirmCards } from "@/hooks/useConfirmCards";
import { useApp } from "@/store/app";
import { Btn, Drawer, Empty, Field, Input, Select, Tag, Textarea } from "@/components/ui";
import { ChatArtifactLinks, ConfirmCardView, TestLaunchTemplates } from "@/components/business";
import { cx } from "@/lib/cx";

const QUICK = [
  { label: "生成用例", text: "请帮我生成用例：" },
  { label: "生成脚本", text: "请帮我生成脚本：" },
  { label: "分析报错", text: "请帮我分析报错：" },
  { label: "哪些流程没测试", text: "这个仓库有哪些主要业务流程，哪些还没有测试？" },
  { label: "改方法影响面", text: "假设修改某个函数，会影响哪些接口和用例？请先用工具查清楚再回答。" },
  { label: "当前安全问题", text: "当前最要紧的安全问题有哪些？" },
];

const MODEL_PRESETS = ["deepseek-flash", "deepseek-v4-pro", "gpt-4o-mini"];

export function Chat() {
  const { data: conversations, setData: setConversations } = useAsync(() => aiApi.conversations(), [], [] as Conversation[]);
  const { data: config, setData: setConfig } = useAsync(() => aiApi.config(), [], { model: "gpt-4o-mini", kbIds: [], systemPrompt: "" } as ChatConfig);
  const { data: llmConfig, setData: setLlmConfig } = useAsync(() => profileApi.llmConfig(), [], null as UserLLMConfig | null);
  // 内建工具（地基二缺陷工具集）：助手对话中可由模型自动调用
  const { data: tools } = useAsync(() => aiApi.tools(), [], [] as { name: string; description: string; scope: string; tags: string[] }[]);
  const [toolsOpen, setToolsOpen] = useState(false);
  const { data: kbs } = useAsync(() => knowledgeApi.list(), [], [] as KnowledgeBase[]);
  const [selectedId, setSelectedId] = useState<string>("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [launchMode, setLaunchMode] = useState(false);
  const [params] = useSearchParams();
  const [draftConfig, setDraftConfig] = useState<ChatConfig | null>(null);
  const timer = useRef<number | null>(null);
  const { toast, projectId } = useApp();

  // 从任务悬浮窗带参进入：选中会话并滚动定位确认卡
  useEffect(() => {
    const cid = params.get("conversation");
    if (cid && conversations.some((c) => c.id === cid)) setSelectedId(cid);
  }, [params, conversations]);
  useEffect(() => {
    const cardId = params.get("card");
    if (cardId) document.getElementById(`confirm-card-${cardId}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [params, messages]);

  const selected = conversations.find((c) => c.id === selectedId) ?? conversations[0];
  const modelOptions = useMemo(() => {
    const options = [...MODEL_PRESETS];
    for (const model of [config.model, llmConfig?.model]) {
      if (model && !options.includes(model)) options.unshift(model);
    }
    return options;
  }, [config.model, llmConfig?.model]);

  useEffect(() => {
    if (!selectedId && conversations[0]) setSelectedId(conversations[0].id);
  }, [conversations, selectedId]);

  useEffect(() => {
    setMessages(selected?.messages ?? []);
  }, [selected?.id]);

  useEffect(() => () => { if (timer.current) window.clearInterval(timer.current); }, []);

  const changeModel = async (model: string) => {
    const previous = config;
    setConfig({ ...config, model });
    try {
      // 用户配置了专属凭证时，模型名必须跟着用户配置走，否则全局旧模型名会被发给错误的模型服务。
      if (llmConfig?.configured) {
        await profileApi.saveLLMConfig({ model });
        setLlmConfig({ ...llmConfig, model });
      } else {
        setConfig(await aiApi.saveConfig({ ...config, model }));
      }
      toast(`模型已切换为 ${model}`);
    } catch (e) {
      setConfig(previous);
      toast(e instanceof Error ? e.message : "模型切换失败");
    }
  };

  const send = async (text?: string) => {
    const content = (text ?? input).trim();
    if (!content || streaming) return;
    setInput("");
    setStreaming(true);
    const userMessage: ChatMessage = { id: `local-${Date.now()}`, role: "user", content };
    setMessages((list) => [...list, userMessage]);
    try {
      const res = await aiApi.send(selected?.id ?? "", content);
      if (!selectedId) setSelectedId(res.conversationId);
      const placeholder: ChatMessage = { ...res.message, content: "" };
      setMessages((list) => [...list, placeholder]);
      let i = 0;
      timer.current = window.setInterval(() => {
        i += 3;
        setMessages((list) => list.map((m) => m.id === placeholder.id ? { ...m, content: res.message.content.slice(0, i), citations: i >= res.message.content.length ? res.message.citations : [], toolCalls: i >= res.message.content.length ? res.message.toolCalls : [], usage: i >= res.message.content.length ? res.message.usage : undefined } : m));
        if (i >= res.message.content.length) {
          if (timer.current) window.clearInterval(timer.current);
          timer.current = null;
          setStreaming(false);
          void aiApi.conversations().then(setConversations);
        }
      }, 18);
    } catch (e) {
      setStreaming(false);
      // 请求失败时后端没有落库，撤掉乐观追加的消息并把原文放回输入框，避免界面出现重复的“幽灵消息”。
      setMessages((list) => list.filter((m) => m.id !== userMessage.id));
      setInput(content);
      toast(e instanceof Error ? e.message : "发送失败");
    }
  };

  const newConversation = async () => {
    if (streaming) return;
    const conv = await aiApi.createConversation();
    setConversations([conv, ...conversations]);
    setSelectedId(conv.id);
    setMessages([]);
  };

  const removeConversation = async (id: string) => {
    const next = await aiApi.removeConversation(id);
    setConversations(next);
    if (selectedId === id) setSelectedId(next[0]?.id ?? "");
  };

  const { submitConfirm, parkConfirm, skipConfirm } = useConfirmCards(selected, messages, setMessages, projectId, toast, (text: string) => void send(text));

  const openContext = () => {
    setDraftConfig(config);
    setContextOpen(true);
  };

  const saveContext = async () => {
    if (!draftConfig) return;
    try {
      setConfig(await aiApi.saveConfig(draftConfig));
      if (llmConfig?.configured && draftConfig.model !== llmConfig.model) {
        await profileApi.saveLLMConfig({ model: draftConfig.model });
        setLlmConfig({ ...llmConfig, model: draftConfig.model });
      }
      setContextOpen(false);
      toast("上下文配置已保存");
    } catch (e) {
      toast(e instanceof Error ? e.message : "保存失败");
    }
  };

  return (
    <div className="grid grid-cols-4 gap-4 h-[calc(100vh-200px)]">
      <div className="bg-white rounded-lg border border-line shadow-sm flex flex-col">
        <div className="flex items-center justify-between px-4 h-11 border-b border-ink-100">
          <h3 className="text-sm font-semibold">会话</h3>
          <Btn v="ghost" onClick={newConversation}>+ 新建</Btn>
        </div>
        <div className="p-2 overflow-y-auto flex-1">
          {conversations.map((c) => (
            <div key={c.id} className={cx("group flex items-center justify-between px-2 py-2 rounded text-xs cursor-pointer", selected?.id === c.id ? "bg-brand-50 text-brand-700" : "hover:bg-ink-50")} onClick={() => !streaming && setSelectedId(c.id)}>
              <div className="min-w-0">
                <div className="truncate">{c.title}</div>
                <div className="text-[11px] text-ink-500">{c.updatedAt}</div>
              </div>
              <button onClick={(e) => { e.stopPropagation(); void removeConversation(c.id); }} className="text-ink-300 hover:text-rose-500 px-1" aria-label="删除会话">×</button>
            </div>
          ))}
          {conversations.length === 0 && <Empty text="暂无会话" className="h-32" />}
        </div>
      </div>

      <section className="col-span-3 bg-white rounded-lg border border-line shadow-sm flex flex-col">
        <div className="flex items-center gap-2 px-4 h-11 border-b border-ink-100 text-xs">
          <span className="font-medium">{selected?.title ?? "新会话"}</span>
          <Tag t={config.model} c="blue" />
          <div className="flex-1" />
          <span className="text-ink-500">知识库：{kbs.filter((k) => config.kbIds.includes(k.id)).map((k) => k.name).join("、") || "未绑定"}</span>
          <Btn v="ghost" onClick={() => setToolsOpen(true)}>可用工具（{tools.length}）</Btn>
          <Btn v="ghost" onClick={openContext}>上下文配置</Btn>
        </div>

        <div className="flex-1 overflow-auto p-4 space-y-4">
          {messages.length === 0 && <Empty text="开始提问，或使用下方快捷指令" />}
          {messages.map((m) => (
            <div key={m.id} className={cx("max-w-[75%] px-3 py-2 rounded-lg text-xs leading-relaxed whitespace-pre-wrap", m.role === "user" ? "ml-auto bg-brand-500 text-white" : "bg-ink-100 text-ink-800")}>
              {m.content || "…"}
              {m.role === "assistant" && m.citations && m.citations.length > 0 && (
                <div className="mt-2 pt-2 border-t border-line/70 space-y-1">
                  <div className="text-[10px] text-ink-500">引用来源</div>
                  {m.citations.map((c) => (
                    <div key={`${c.doc}-${c.chunk}`} className="flex justify-between gap-2 text-[11px] text-ink-500">
                      <span className="truncate">{c.doc} · {c.chunk}</span>
                      <span className="text-brand-600 shrink-0">{c.score.toFixed(2)}</span>
                    </div>
                  ))}
                </div>
              )}
              {m.role === "assistant" && m.toolCalls && m.toolCalls.length > 0 && (
                <div className="mt-2 pt-2 border-t border-line/70 text-[11px] text-ink-500">
                  <div className="text-[10px] text-ink-500">工具调用</div>
                  {m.toolCalls.map((t, i) => <div key={`${t.name}-${i}`} className="font-mono">{t.name}({t.args}) → {t.result}</div>)}
                </div>
              )}
              {m.role === "assistant" && m.usage && (
                <div className="mt-1 text-[10px] text-ink-500">Token：{m.usage.prompt} 输入 / {m.usage.completion} 输出</div>
              )}
              {m.role === "assistant" && <ChatArtifactLinks toolCalls={m.toolCalls} projectId={projectId} />}
              {m.role === "assistant" && m.confirm && (
                <div id={`confirm-card-${m.confirm.id}`}>
                  <ConfirmCardView
                    card={m.confirm}
                    onSubmit={(summary) => submitConfirm(m.id, summary)}
                    onSkip={() => skipConfirm(m.id)}
                    onPark={() => void parkConfirm(m.id)}
                  />
                </div>
              )}
            </div>
          ))}
        </div>

        {launchMode && (
          <TestLaunchTemplates
            onPick={(prompt) => { setInput(prompt); setLaunchMode(false); }}
            onClose={() => setLaunchMode(false)}
          />
        )}

        <div className="px-4 py-2 border-t border-ink-100 flex gap-2">
          <button
            onClick={() => setLaunchMode((v) => !v)}
            className={cx("px-2 py-1 rounded-full border text-[11px] font-medium", launchMode ? "border-brand-500 bg-brand-50 text-brand-600" : "border-ink-300 text-ink-600 hover:border-brand-500")}
          >
            发起测试
          </button>
          <span className="w-px self-stretch bg-ink-100" />
          {QUICK.map((q) => <button key={q.label} onClick={() => { setInput(q.text); }} className="px-2 py-1 rounded-full border border-ink-300 text-[11px] text-ink-600 hover:border-brand-500">{q.label}</button>)}
        </div>

        <div className="flex gap-2 p-3 border-t border-ink-100">
          <Select opts={modelOptions} value={config.model} onChange={(e) => void changeModel(e.target.value)} />
          <Input value={input} onChange={(e) => setInput(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter") void send(); }} placeholder="输入问题，Enter 发送" className="flex-1" />
          <Btn onClick={() => send()} disabled={streaming}>{streaming ? "生成中…" : "发送"}</Btn>
        </div>
      </section>

            <Drawer open={toolsOpen} title="可用工具" onClose={() => setToolsOpen(false)}>
        <div className="space-y-2">
          <p className="text-[11px] text-ink-500">
            模型在对话中按需调用；写操作一律走「缺陷草稿 → 人工确认」，且受状态机与项目权限约束。
          </p>
          {tools.map((t) => (
            <div key={t.name} className="rounded border border-ink-100 p-2">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[11px] text-ink-800">{t.name}</span>
                <Tag t={t.scope === "write" ? "写" : "读"} c={t.scope === "write" ? "amber" : "gray"} dot={false} />
              </div>
              <div className="mt-1 text-[11px] text-ink-500">{t.description}</div>
            </div>
          ))}
          {tools.length === 0 && <div className="text-[11px] text-ink-400">未发现内建工具</div>}
        </div>
      </Drawer>

<Drawer open={contextOpen} title="上下文配置" onClose={() => setContextOpen(false)} footer={<><Btn v="ghost" onClick={() => setContextOpen(false)}>取消</Btn><Btn onClick={saveContext}>保存</Btn></>}>
        {draftConfig && (
          <div className="space-y-4">
            <Field label="模型"><Select opts={modelOptions} className="w-full" value={draftConfig.model} onChange={(e) => setDraftConfig({ ...draftConfig, model: e.target.value })} /></Field>
            <Field label="绑定知识库" as="div">
              <div className="space-y-2 mt-1">
                {kbs.map((k) => (
                  <label key={k.id} className="flex items-center gap-2 text-xs">
                    <input type="checkbox" checked={draftConfig.kbIds.includes(k.id)} onChange={() => setDraftConfig({ ...draftConfig, kbIds: draftConfig.kbIds.includes(k.id) ? draftConfig.kbIds.filter((id) => id !== k.id) : [...draftConfig.kbIds, k.id] })} />
                    {k.name} <span className="text-[11px] text-ink-500">{k.docs} 文档</span>
                  </label>
                ))}
              </div>
            </Field>
            <Field label="系统提示词"><Textarea className="w-full h-40" value={draftConfig.systemPrompt} onChange={(e) => setDraftConfig({ ...draftConfig, systemPrompt: e.target.value })} /></Field>
          </div>
        )}
      </Drawer>
    </div>
  );
}
