import { useEffect, useState } from "react";
import { apiTestApi } from "@/api";
import { Btn, Modal, Tag } from "@/components/ui";

const ERROR_PATTERN = /error|exception|traceback|failed|失败|异常|错误/i;

/** 平台后端日志 tail：执行失败时展示后台报错。 */
export function BackendLogModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [lines, setLines] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [onlyErrors, setOnlyErrors] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError("");
    apiTestApi.logTail(120)
      .then((result) => setLines(result.lines ?? []))
      .catch((e: unknown) => setError(e instanceof Error ? e.message : "日志读取失败"))
      .finally(() => setLoading(false));
  }, [open]);

  const shown = onlyErrors ? lines.filter((line) => ERROR_PATTERN.test(line)) : lines;
  return (
    <Modal open={open} title="后台日志" onClose={onClose} width="max-w-4xl"
      footer={<><Btn v="ghost" onClick={onClose}>关闭</Btn></>}>
      <div className="space-y-2">
        <div className="flex items-center gap-2">
          <Tag t={onlyErrors ? "仅错误" : "全部"} c={onlyErrors ? "red" : "gray"} dot={false} />
          <Btn v="ghost" size="sm" onClick={() => setOnlyErrors(!onlyErrors)}>
            {onlyErrors ? "显示全部日志" : "只看错误"}
          </Btn>
          <span className="text-[10px] text-ink-400">最近 {lines.length} 行；错误行高亮</span>
        </div>
        {loading && <div className="py-6 text-center text-[11px] text-ink-400">读取后台日志…</div>}
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
        {!loading && !error && shown.length === 0 && (
          <div className="py-6 text-center text-[11px] text-ink-400">
            {onlyErrors ? "最近日志中没有错误行" : "暂无后台日志"}
          </div>
        )}
        {shown.length > 0 && (
          <pre className="max-h-[60vh] overflow-auto rounded-lg bg-slate-900 p-3 text-[10px] leading-4">
            {shown.map((line, index) => (
              <div key={index} className={ERROR_PATTERN.test(line) ? "text-rose-300" : "text-slate-300"}>{line}</div>
            ))}
          </pre>
        )}
      </div>
    </Modal>
  );
}
