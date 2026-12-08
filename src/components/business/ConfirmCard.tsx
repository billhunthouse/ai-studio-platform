import { useState } from "react";
import type { ConfirmCard } from "@/api/types";
import { Btn, Select } from "@/components/ui";
import { cx } from "@/lib/cx";

/**
 * 结构化确认卡（批次 2）：助手消息里的表单式确认请求。
 * 提交结果被格式化为用户消息摘要回传会话；支持「不回答」与「转后台等待」。
 */
export function ConfirmCardView({
  card,
  onSubmit,
  onSkip,
  onPark,
}: {
  card: ConfirmCard;
  /** 提交：回传格式化摘要文本 */
  onSubmit: (summary: string) => void;
  onSkip: () => void;
  onPark: () => void;
}) {
  const [excluded, setExcluded] = useState<string[]>([]);
  const [next, setNext] = useState(card.nextOptions[0] ?? "");
  const [note, setNote] = useState("");
  const readOnly = card.status !== "pending";

  const submit = () => {
    const parts = [`【确认卡答复】${card.title}`];
    const excludedLabels = card.items.filter((i) => excluded.includes(i.key)).map((i) => i.label);
    parts.push(excludedLabels.length ? `排除：${excludedLabels.join("、")}` : "保留全部条目");
    if (next) parts.push(`下一步：${next}`);
    if (note.trim()) parts.push(`补充：${note.trim()}`);
    onSubmit(parts.join("；"));
  };

  return (
    <div className={cx("mt-2 rounded-lg border bg-white p-3", readOnly ? "border-ink-100 opacity-80" : "border-brand-200")}>
      <div className="flex items-center justify-between">
        <div className="text-[12px] font-semibold text-ink-800">{card.title}</div>
        <span className={cx("text-[10px] font-medium", card.status === "submitted" ? "text-emerald-600" : card.status === "skipped" ? "text-ink-400" : "text-brand-600")}>
          {card.status === "submitted" ? "已提交" : card.status === "skipped" ? "已跳过" : card.parked ? "已转后台等待" : "等待处理"}
        </span>
      </div>
      <div className="mt-1 text-[11px] leading-5 text-ink-500">{card.description}</div>

      {card.items.length > 0 && (
        <div className="mt-2 space-y-1">
          <div className="text-[10px] text-ink-400">不需要的项（勾选排除，不勾表示全部保留）：</div>
          <div className="max-h-40 space-y-1 overflow-auto">
            {card.items.map((item) => (
              <label key={item.key} className={cx("flex items-center gap-2 rounded px-2 py-1 text-[12px]", readOnly ? "cursor-default" : "cursor-pointer hover:bg-ink-50")}>
                <input
                  type="checkbox"
                  disabled={readOnly}
                  checked={excluded.includes(item.key)}
                  onChange={(e) => setExcluded((prev) => e.target.checked ? [...prev, item.key] : prev.filter((k) => k !== item.key))}
                />
                <span className="truncate">{item.label}</span>
              </label>
            ))}
          </div>
        </div>
      )}

      {card.nextOptions.length > 0 && (
        <div className="mt-2 flex items-center gap-2">
          <span className="text-[10px] text-ink-400">接下来：</span>
          <Select opts={card.nextOptions} value={next} onChange={(e) => setNext(e.target.value)} disabled={readOnly} />
        </div>
      )}

      {!readOnly && (
        <input
          className="mt-2 h-8 w-full rounded-lg border border-line bg-white px-3 text-[12px] text-ink-700 placeholder:text-ink-300 focus:border-brand-500 focus:outline-none"
          placeholder={card.freeTextPlaceholder ?? "要补充或修改的内容（可不填）"}
          value={note}
          onChange={(e) => setNote(e.target.value)}
        />
      )}

      {!readOnly && (
        <div className="mt-3 flex items-center justify-between">
          <button type="button" onClick={onPark} className="text-[11px] text-ink-400 hover:text-ink-600">
            转后台等待，稍后处理
          </button>
          <div className="flex gap-2">
            <Btn v="ghost" size="sm" onClick={onSkip}>不回答</Btn>
            <Btn size="sm" onClick={submit}>提交</Btn>
          </div>
        </div>
      )}
    </div>
  );
}
