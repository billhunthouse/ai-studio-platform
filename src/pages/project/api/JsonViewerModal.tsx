import { useMemo } from "react";
import { Btn, Modal } from "@/components/ui";

function pretty(text: string): string {
  const trimmed = (text || "").trim();
  if (!trimmed) return "（空响应）";
  try {
    return JSON.stringify(JSON.parse(trimmed), null, 2);
  } catch {
    return trimmed;
  }
}

/** 响应体格式化查看。 */
export function JsonViewerModal({ open, onClose, title = "响应结果", body }: {
  open: boolean;
  onClose: () => void;
  title?: string;
  body: string;
}) {
  const text = useMemo(() => pretty(body), [body]);
  return (
    <Modal open={open} title={title} onClose={onClose} width="max-w-4xl"
      footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
      <pre className="max-h-[65vh] overflow-auto rounded-lg bg-slate-900 p-4 text-[11px] leading-5 text-emerald-300">{text}</pre>
    </Modal>
  );
}
