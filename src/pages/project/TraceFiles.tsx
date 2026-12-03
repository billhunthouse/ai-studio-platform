import { useEffect, useMemo, useState } from "react";
import { codeviewsApi, reposApi } from "@/api";
import type { FileDetail, FileTreeResult, Repo } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Select, Tag } from "@/components/ui";
import { CallgraphSymbol } from "@/components/business";
import { FileTree } from "./codefiles/FileTree";

type SideTab = "structure" | "deps";

/**
 * 文件视图（对照代码分析手册 3.1）：目录树 + 源码 + 结构/依赖。
 * 只读；方法点击打开符号详情（可关联用例、跳变更影响）。
 */
export function TraceFiles() {
  const { toast } = useApp();
  const { data: repos } = useAsync(() => reposApi.list(), [], [] as Repo[]);
  const readyRepos = repos.filter((r) => r.status === "已就绪");
  const [repoId, setRepoId] = useState("");
  const [path, setPath] = useState("");
  const [tree, setTree] = useState<FileTreeResult | null>(null);
  const [detail, setDetail] = useState<FileDetail | null>(null);
  const [tab, setTab] = useState<SideTab>("structure");
  const [symbol, setSymbol] = useState<{ open: boolean; methodId: string }>({ open: false, methodId: "" });
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!repoId && readyRepos.length > 0) setRepoId(readyRepos[0].id);
  }, [readyRepos.length]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!repoId) { setTree(null); setDetail(null); return; }
    // 切换仓库先清空旧文件，避免用上一个仓库的路径去请求
    setPath("");
    setDetail(null);
    setLoading(true);
    codeviewsApi.files(repoId)
      .then((doc) => {
        setTree(doc);
        if (doc.files.length > 0 && !doc.files.some((f) => f.path === path)) setPath(doc.files[0].path);
      })
      .catch((err) => toast(err instanceof Error ? err.message : "读取文件树失败"))
      .finally(() => setLoading(false));
  }, [repoId]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!repoId || !path) { setDetail(null); return; }
    setLoading(true);
    codeviewsApi.file(repoId, path)
      .then(setDetail)
      .catch((err) => toast(err instanceof Error ? err.message : "读取文件失败"))
      .finally(() => setLoading(false));
  }, [repoId, path]); // eslint-disable-line react-hooks/exhaustive-deps

  // 每行属于哪个方法（左色带：绿=有测试、琥珀=无测试）
  const lineMethod = useMemo(() => {
    const map = new Map<number, { covered: boolean }>();
    for (const m of detail?.methods ?? []) {
      for (let line = m.line; line <= m.endLine; line += 1) {
        if (!map.has(line)) map.set(line, { covered: m.covered });
      }
    }
    return map;
  }, [detail]);

  const jump = (line: number) => {
    document.getElementById(`src-line-${line}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  };

  return (
    <div className="space-y-4">
      <Card title="文件视图" extra={
        <div className="flex items-center gap-2">
          <Select className="w-56" opts={readyRepos.map((r) => r.system || r.name)}
            value={readyRepos.find((r) => r.id === repoId)?.system || ""}
            onChange={(e) => setRepoId(readyRepos.find((r) => (r.system || r.name) === e.target.value)?.id ?? "")} />
          <span className="text-[10px] text-ink-400">只读源码 · 不执行仓库代码</span>
        </div>
      }>
        {readyRepos.length === 0 && <div className="text-[11px] text-ink-400">没有已就绪的仓库：请先在「仓库接入」完成克隆。</div>}
        {tree && (
          <div className="grid grid-cols-12 gap-3" style={{ minHeight: 560 }}>
            <div className="col-span-3 min-h-0 rounded-lg border border-ink-100 p-2">
              <FileTree files={tree.files} selected={path} onSelect={setPath} />
            </div>

            <div className="col-span-6 min-h-0 overflow-hidden rounded-lg border border-ink-100">
              <div className="flex items-center gap-2 border-b border-ink-100 px-3 py-2">
                <span className="truncate font-mono text-[11px] text-ink-600">{detail?.path ?? "选择文件"}</span>
                {detail && <Tag t={`${detail.lineCount} 行`} c="gray" dot={false} />}
                {detail?.truncated && <Tag t="已截断显示" c="amber" dot={false} />}
              </div>
              <div className="max-h-[520px] overflow-auto">
                <table className="w-full border-collapse font-mono text-[11px] leading-5">
                  <tbody>
                    {(detail?.lines ?? []).map((text, index) => {
                      const line = index + 1;
                      const method = lineMethod.get(line);
                      return (
                        <tr key={line} id={`src-line-${line}`} className="hover:bg-ink-50">
                          <td className="w-10 select-none border-r border-ink-100 pr-2 text-right text-ink-300">{line}</td>
                          <td className={`w-1 ${method ? (method.covered ? "bg-emerald-300" : "bg-amber-300") : ""}`} />
                          <td className="whitespace-pre px-2 text-ink-700">{text || " "}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {!detail && !loading && <div className="p-6 text-center text-xs text-ink-400">从左侧选择一个文件</div>}
              </div>
            </div>

            <div className="col-span-3 min-h-0 rounded-lg border border-ink-100 p-2">
              <div className="mb-2 flex gap-1">
                <Btn v={tab === "structure" ? "primary" : "ghost"} size="sm" onClick={() => setTab("structure")}>结构</Btn>
                <Btn v={tab === "deps" ? "primary" : "ghost"} size="sm" onClick={() => setTab("deps")}>依赖</Btn>
              </div>
              <div className="max-h-[500px] overflow-y-auto">
                {tab === "structure" && (
                  <div className="space-y-1">
                    {(detail?.methods ?? []).map((m) => (
                      <button key={m.id} onClick={() => { jump(m.line); setSymbol({ open: true, methodId: m.id }); }}
                        className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-[11px] hover:bg-ink-50">
                        <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${m.covered ? "bg-emerald-500" : "bg-rose-500"}`} />
                        <span className="truncate font-mono text-ink-700">{m.id}</span>
                        <span className="ml-auto text-[10px] text-ink-400">L{m.line}</span>
                      </button>
                    ))}
                    {detail && detail.methods.length === 0 && (
                      <div className="text-[10px] text-ink-400">{detail.note || "该文件没有解析到方法"}</div>
                    )}
                  </div>
                )}
                {tab === "deps" && detail && (
                  <div className="space-y-2 text-[11px]">
                    <DepList title="依赖（它调用的文件）" items={detail.dependsOn} onOpen={setPath} />
                    <DepList title="被依赖（谁调用它）" items={detail.dependedBy} onOpen={setPath} />
                    <DepList title="引用它的测试文件" items={detail.tests} onOpen={setPath} />
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </Card>

      <CallgraphSymbol open={symbol.open} repoId={repoId} methodId={symbol.methodId}
        onClose={() => setSymbol({ open: false, methodId: "" })} />
    </div>
  );
}

function DepList({ title, items, onOpen }: { title: string; items: string[]; onOpen: (path: string) => void }) {
  return (
    <div>
      <div className="mb-1 text-[10px] font-medium text-ink-500">{title}（{items.length}）</div>
      {items.length === 0 && <div className="text-[10px] text-ink-400">无</div>}
      {items.map((item) => (
        <button key={item} onClick={() => onOpen(item)}
          className="block w-full truncate rounded px-1 py-0.5 text-left font-mono text-[10px] text-brand-600 hover:bg-brand-50"
          title={item}>{item}</button>
      ))}
    </div>
  );
}