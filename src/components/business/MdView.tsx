import { useMemo, type ReactNode } from "react";
import { cx } from "@/lib/cx";

/**
 * 轻量 Markdown 子集渲染（批次 2）：助手回复用。
 * 支持：## 标题、**加粗**、`行内代码`、```代码块、| 表格 |、- / 1. 列表、--- 分割线、段落。
 * 不渲染原始 HTML（纯文本转义），不引第三方依赖。
 */
export function MdView({ text, className }: { text: string; className?: string }) {
  const blocks = useMemo(() => splitBlocks(text), [text]);
  return (
    <div className={cx("space-y-2 text-[12px] leading-relaxed", className)}>
      {blocks.map((b, i) => <Block key={i} block={b} />)}
    </div>
  );
}

type Block_ =
  | { kind: "heading"; level: number; text: string }
  | { kind: "code"; lang: string; code: string }
  | { kind: "table"; head: string[]; rows: string[][] }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "hr" }
  | { kind: "para"; text: string };

function splitBlocks(text: string): Block_[] {
  const lines = text.split("\n");
  const out: Block_[] = [];
  let para: string[] = [];
  const flushPara = () => { if (para.length) { out.push({ kind: "para", text: para.join("\n") }); para = []; } };

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    // 代码块
    if (line.trimStart().startsWith("```")) {
      flushPara();
      const lang = line.trim().slice(3);
      const buf: string[] = [];
      while (++i < lines.length && !lines[i].trimStart().startsWith("```")) buf.push(lines[i]);
      out.push({ kind: "code", lang, code: buf.join("\n") });
      continue;
    }
    // 标题
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    if (h) { flushPara(); out.push({ kind: "heading", level: h[1].length, text: h[2] }); continue; }
    // 分割线
    if (/^\s*(-{3,}|\*{3,})\s*$/.test(line)) { flushPara(); out.push({ kind: "hr" }); continue; }
    // 表格（| a | b | 起头，下一行为分隔行）
    if (line.trim().startsWith("|") && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      flushPara();
      const head = splitRow(line);
      const rows: string[][] = [];
      i += 2;
      while (i < lines.length && lines[i].trim().startsWith("|")) { rows.push(splitRow(lines[i])); i++; }
      i--;
      out.push({ kind: "table", head, rows });
      continue;
    }
    // 列表
    if (/^\s*[-*]\s+/.test(line)) {
      flushPara();
      const items: string[] = [];
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*[-*]\s+/, "")); i++; }
      i--;
      out.push({ kind: "list", ordered: false, items });
      continue;
    }
    if (/^\s*\d+\.\s+/.test(line)) {
      flushPara();
      const items: string[] = [];
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) { items.push(lines[i].replace(/^\s*\d+\.\s+/, "")); i++; }
      i--;
      out.push({ kind: "list", ordered: true, items });
      continue;
    }
    // 空行断段
    if (!line.trim()) { flushPara(); continue; }
    para.push(line);
  }
  flushPara();
  return out;
}

function splitRow(line: string): string[] {
  return line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
}

/** 行内：**加粗**、`行内代码` */
function inline(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0, m: RegExpExecArray | null, k = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const raw = m[0];
    if (raw.startsWith("**")) parts.push(<strong key={k++} className="font-semibold">{raw.slice(2, -2)}</strong>);
    else parts.push(<code key={k++} className="rounded bg-ink-800/10 px-1 py-0.5 font-mono text-[11px]">{raw.slice(1, -1)}</code>);
    last = m.index + raw.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

function Block({ block }: { block: Block_ }) {
  switch (block.kind) {
    case "heading": {
      const cls = block.level <= 2 ? "text-[13px] font-semibold text-current" : "text-[12px] font-semibold text-current";
      return <div className={cx(cls, "pt-1")}>{inline(block.text)}</div>;
    }
    case "code":
      return (
        <pre className="overflow-x-auto rounded-lg bg-ink-950 p-3 font-mono text-[11px] leading-5 text-ink-100">
          {block.lang && <div className="mb-1 text-[10px] text-ink-400">{block.lang}</div>}
          {block.code}
        </pre>
      );
    case "table":
      return (
        <div className="overflow-x-auto rounded-lg border border-line/60">
          <table className="w-full border-collapse text-[11px]">
            <thead>
              <tr className="bg-ink-800/5">
                {block.head.map((h, i) => <th key={i} className="border-b border-line/60 px-2 py-1.5 text-left font-medium">{inline(h)}</th>)}
              </tr>
            </thead>
            <tbody>
              {block.rows.map((r, i) => (
                <tr key={i} className="border-b border-line/40 last:border-0">
                  {r.map((c, j) => <td key={j} className="px-2 py-1.5 align-top">{inline(c)}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "list":
      return block.ordered ? (
        <ol className="list-decimal space-y-1 pl-5">{block.items.map((it, i) => <li key={i}>{inline(it)}</li>)}</ol>
      ) : (
        <ul className="list-disc space-y-1 pl-5">{block.items.map((it, i) => <li key={i}>{inline(it)}</li>)}</ul>
      );
    case "hr":
      return <hr className="border-line/50" />;
    default:
      return <div className="whitespace-pre-wrap">{inline(block.text)}</div>;
  }
}
