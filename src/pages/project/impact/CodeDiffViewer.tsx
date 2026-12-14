import { useEffect, useState } from "react";
import type { CodeDiffPayload } from "@/api/types";
import { Tag } from "@/components/ui";

const STATUS_LABEL: Record<string, string> = { A: "新增", M: "修改", D: "删除", R: "重命名" };
const STATUS_TONE: Record<string, "green" | "amber" | "red" | "blue" | "gray"> = {
  A: "green", M: "amber", D: "red", R: "blue",
};

/** 代码变更展示：文件树 + 统一 diff 查看器。 */
export function CodeDiffViewer({ diff }: { diff?: CodeDiffPayload }) {
  const [selected, setSelected] = useState("");
  useEffect(() => {
    if (!diff) return;
    setSelected((current) => {
      if (current && diff.files.some((file) => file.path === current)) return current;
      return diff.files[0]?.path ?? "";
    });
  }, [diff]);
  if (!diff) return null;
  const file = diff.files.find((item) => item.path === selected) ?? diff.files[0];
  return (
    <div className="rounded-xl border border-line p-3">
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="text-[12px] font-medium text-ink-800">代码变更对比（{diff.summary.files} 个文件）</span>
        <span className="flex-1" />
        <Tag t={`+${diff.summary.additions}`} c="green" dot={false} />
        <Tag t={`-${diff.summary.deletions}`} c="red" dot={false} />
        <Tag t={diff.mode === "git" ? "git diff" : "快照文件清单"} c="blue" dot={false} />
        {diff.truncated && <Tag t="展示已截断" c="amber" dot={false} />}
      </div>
      {diff.note && <div className="mb-3 rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-500">{diff.note}</div>}
      {diff.files.length === 0 ? (
        <div className="py-6 text-center text-[11px] text-ink-400">没有可展示的代码差异</div>
      ) : (
        <div className="grid gap-3 md:grid-cols-[260px_1fr]">
          <div className="max-h-[460px] space-y-1 overflow-auto rounded-lg border border-line p-2">
            {diff.files.map((item) => (
              <button key={item.path} type="button" onClick={() => setSelected(item.path)}
                className={`w-full rounded-md px-2 py-1.5 text-left text-[11px] ${selected === item.path ? "bg-brand-50 ring-1 ring-brand-200" : "hover:bg-ink-50"}`}>
                <div className="flex items-center gap-1.5">
                  <Tag t={STATUS_LABEL[item.status] ?? item.status} c={STATUS_TONE[item.status] ?? "gray"} dot={false} />
                  <span className="min-w-0 flex-1 truncate font-mono text-[10px] text-ink-700" title={item.path}>{item.path}</span>
                </div>
                <div className="mt-0.5 flex items-center gap-2 pl-1 text-[10px] text-ink-400">
                  <span className="text-emerald-600">+{item.additions}</span>
                  <span className="text-rose-600">-{item.deletions}</span>
                  <span>{item.hunks.length} 个变更块</span>
                </div>
              </button>
            ))}
          </div>
          <div className="min-w-0 rounded-lg border border-line">
            {file ? (
              <>
                <div className="flex flex-wrap items-center gap-2 border-b border-ink-100 bg-ink-50/70 px-3 py-2">
                  <span className="min-w-0 flex-1 truncate font-mono text-[11px] font-medium text-ink-800" title={file.path}>{file.path}</span>
                  <Tag t={`+${file.additions} / -${file.deletions}`} c="gray" dot={false} />
                  {file.truncated && <Tag t="文件 diff 已截断" c="amber" dot={false} />}
                </div>
                {file.note && <div className="border-b border-ink-100 px-3 py-2 text-[10px] text-ink-400">{file.note}</div>}
                {file.hunks.length === 0 ? (
                  <div className="p-4 text-[11px] text-ink-400">
                    {file.binary ? "二进制文件不展示内容" : file.note || "没有可展示的逐行 diff"}
                  </div>
                ) : (
                  <div className="max-h-[420px] overflow-auto font-mono text-[11px] leading-5">
                    {file.hunks.map((hunk, index) => (
                      <div key={`${hunk.header}-${index}`}>
                        <div className="border-y border-ink-100 bg-sky-50 px-3 py-0.5 text-[10px] text-sky-700">
                          {hunk.header}{hunk.section ? ` ${hunk.section}` : ""}
                        </div>
                        {hunk.lines.map((line, lineIndex) => (
                          <div key={lineIndex}
                            className={`flex gap-2 px-2 ${line.type === "add" ? "bg-emerald-50 text-emerald-900" : line.type === "del" ? "bg-rose-50 text-rose-900" : "text-ink-700"}`}>
                            <span className="w-9 shrink-0 select-none text-right text-[10px] text-ink-300">{line.oldNo ?? ""}</span>
                            <span className="w-9 shrink-0 select-none text-right text-[10px] text-ink-300">{line.newNo ?? ""}</span>
                            <span className="w-3 shrink-0 select-none text-ink-400">{line.type === "add" ? "+" : line.type === "del" ? "-" : " "}</span>
                            <span className="whitespace-pre">{line.text || " "}</span>
                          </div>
                        ))}
                      </div>
                    ))}
                  </div>
                )}
              </>
            ) : <div className="p-4 text-[11px] text-ink-400">请选择文件查看 diff</div>}
          </div>
        </div>
      )}
    </div>
  );
}
