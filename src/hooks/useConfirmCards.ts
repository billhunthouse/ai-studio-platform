import { useRef } from "react";
import { aiApi, tasksApi } from "@/api";
import type { ChatMessage, Conversation } from "@/api/types";

/**
 * 确认卡操作 hook（批次 2）：提交/跳过/转后台等待，状态持久化到后端会话消息，
 * 挂起时创建「待人工确认」任务记录（含跳回链接），处理后完成该任务。
 */
export function useConfirmCards(
  selected: Conversation | undefined,
  messages: ChatMessage[],
  setMessages: React.Dispatch<React.SetStateAction<ChatMessage[]>>,
  projectId: string,
  toast: (text: string) => void,
  send: (text: string) => void,
  isStreaming?: () => boolean,
) {
  const parkedTasks = useRef<Record<string, string>>({}); // cardId → 任务记录 id

  const updateConfirm = (messageId: string, status: "submitted" | "skipped" | "pending", parked?: boolean) => {
    setMessages((list) => list.map((m) => m.id === messageId && m.confirm ? { ...m, confirm: { ...m.confirm, status, parked: parked ?? m.confirm.parked } } : m));
    if (selected) void aiApi.patchConfirm(selected.id, messageId, status, parked).catch(() => undefined);
    // 已挂起的任务在提交/跳过后标记完成
    if (status !== "pending") {
      const cardId = messages.find((m) => m.id === messageId)?.confirm?.id;
      const taskId = cardId ? parkedTasks.current[cardId] : undefined;
      if (taskId) { void tasksApi.finish(taskId, true, "已在会话中处理").catch(() => undefined); delete parkedTasks.current[cardId!]; }
    }
  };

  const submitConfirm = (messageId: string, summary: string) => {
    updateConfirm(messageId, "submitted", false);
    // 回复仍在生成（打字机/工具循环）时直接 send 会被 streaming 守卫丢弃——等流结束再回传
    if (isStreaming?.()) {
      toast("回复生成中，答复将在生成完成后自动提交");
      const timer = window.setInterval(() => {
        if (!isStreaming()) { window.clearInterval(timer); send(summary); }
      }, 500);
      window.setTimeout(() => window.clearInterval(timer), 180000);
      return;
    }
    send(summary);
  };

  const parkConfirm = async (messageId: string) => {
    const message = messages.find((m) => m.id === messageId);
    if (!message?.confirm || !selected) return;
    updateConfirm(messageId, "pending", true);
    const task = await tasksApi.create(
      `待人工确认：${message.confirm.title}（来自会话「${selected.title}」）`,
      "待人工确认",
      `/project/${projectId}/ai/chat?conversation=${selected.id}&card=${message.confirm.id}`,
    );
    parkedTasks.current[message.confirm.id] = task.id;
    toast("已转入后台等待，可在任务悬浮窗查看");
  };

  return { submitConfirm, parkConfirm, skipConfirm: (messageId: string) => { updateConfirm(messageId, "skipped"); toast("已跳过该确认"); } };
}
