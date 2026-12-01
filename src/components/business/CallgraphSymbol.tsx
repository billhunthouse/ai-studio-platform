import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { callgraphApi, testcasesApi } from "@/api";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Select } from "@/components/ui";
import { DetailDrawer } from "./DetailDrawer";

interface Props {
  open: boolean;
  repoId: string;
  methodId: string;
  onClose: () => void;
}

/**
 * 符号详情（对照代码分析手册 3.2）：
 * 调用方/被调方、测试标记、同名提示、关联测试用例（变更影响据此推荐重跑）。
 */
export function CallgraphSymbol({ open, repoId, methodId, onClose }: Props) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [symbol, setSymbol] = useState<Awaited<ReturnType<typeof callgraphApi.symbol>> | null>(null);
  const [links, setLinks] = useState<Awaited<ReturnType<typeof callgraphApi.linksOfMethod>>>([]);
  const [cases, setCases] = useState<TestCase[]>([]);
  const [caseId, setCaseId] = useState("");
  const [error, setError] = useState("");

  const reload = async () => {
    if (!open || !methodId) return;
    try {
      setError("");
      setSymbol(await callgraphApi.symbol(methodId, repoId));
      setLinks(await callgraphApi.linksOfMethod(methodId, repoId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "读取符号失败");
      setSymbol(null);
    }
  };

  useEffect(() => { void reload(); }, [open, methodId, repoId]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (open && cases.length === 0) {
      void testcasesApi.list().then((items) => setCases(items.filter((c) => !(c as { archived?: boolean }).archived))).catch(() => undefined);
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const link = async () => {
    if (!caseId) { toast("请选择要关联的用例"); return; }
    try {
      await callgraphApi.linkCase({ caseId, repoId, methodId });
      setCaseId("");
      await reload();
      toast("已关联：变更影响会把这条用例列为应重跑");
    } catch (err) {
      toast(err instanceof Error ? err.message : "关联失败");
    }
  };

  const unlink = async (linkedCaseId: string) => {
    await callgraphApi.unlinkCase(linkedCaseId, repoId, methodId);
    await reload();
    toast("已解除关联");
  };

  const testLabel = symbol?.testStatus === "direct" ? "有直接测试"
    : symbol?.testStatus === "indirect" ? "仅间接走到（被其他测试沿调用链覆盖）" : "没有测试走到";

  return (
    <DetailDrawer
      open={open}
      title={symbol ? `符号 · ${symbol.id}` : "符号详情"}
      onClose={onClose}
      fields={symbol ? [
        { label: "位置", value: <span className="font-mono text-[11px]">{symbol.file}:{symbol.line}</span> },
        { label: "测试情况", value: testLabel },
        { label: "被调用", value: `${symbol.fanIn} 处` },
        { label: "调用", value: `${symbol.callees.length} 个` },
        { label: "同名定义", value: symbol.sameNameCount ? `还有 ${symbol.sameNameCount} 个同名定义（按名解析可能连错）` : "无" },
      ] : []}
      footer={symbol ? (
        <Btn v="primary" onClick={() => navigate(
          `/project/${projectId}/trace/impact?mode=function&repoId=${encodeURIComponent(repoId)}&methodId=${encodeURIComponent(symbol.id)}`)}>
          改它会影响什么
        </Btn>
      ) : undefined}
    >
      {error && <div className="text-xs text-rose-600">{error}</div>}
      {symbol && (
        <div className="space-y-3">
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-500">
              调用它的（{symbol.callers.length}
              {(symbol.runtimeCallers ?? []).filter((id) => !symbol.callers.includes(id)).length > 0
                ? ` + ${(symbol.runtimeCallers ?? []).filter((id) => !symbol.callers.includes(id)).length} 运行时`
                : ""}）
            </div>
            {(symbol.callers.length === 0 && (symbol.runtimeCallers ?? []).length === 0) && (
              <div className="text-[11px] text-ink-400">没有调用方（可能是入口或疑似无用代码）</div>
            )}
            <div className="flex flex-wrap gap-1">
              {symbol.callers.map((id) => (
                <span key={id} className="rounded bg-ink-50 px-1.5 py-0.5 font-mono text-[10px] text-ink-600">{id}</span>
              ))}
              {(symbol.runtimeCallers ?? []).filter((id) => !symbol.callers.includes(id)).map((id) => (
                <span key={`r-${id}`} className="rounded bg-sky-50 px-1.5 py-0.5 font-mono text-[10px] text-sky-700">
                  {id}<span className="ml-1 text-[9px] text-sky-500">运行时</span>
                </span>
              ))}
            </div>
          </div>
          <div>
            <div className="mb-1 text-[11px] font-medium text-ink-500">
              它调用的（{symbol.callees.length}
              {(symbol.runtimeCallees ?? []).filter((id) => !symbol.callees.includes(id)).length > 0
                ? ` + ${(symbol.runtimeCallees ?? []).filter((id) => !symbol.callees.includes(id)).length} 运行时`
                : ""}）
            </div>
            <div className="flex flex-wrap gap-1">
              {symbol.callees.map((id) => (
                <span key={id} className="rounded bg-ink-50 px-1.5 py-0.5 font-mono text-[10px] text-ink-600">{id}</span>
              ))}
              {(symbol.runtimeCallees ?? []).filter((id) => !symbol.callees.includes(id)).map((id) => (
                <span key={`r-${id}`} className="rounded bg-sky-50 px-1.5 py-0.5 font-mono text-[10px] text-sky-700">
                  {id}<span className="ml-1 text-[9px] text-sky-500">运行时</span>
                </span>
              ))}
            </div>
          </div>

          <div className="rounded-lg border border-ink-100 p-2.5">
            <div className="mb-1.5 text-[11px] font-medium text-ink-600">关联的测试用例（{links.length}）</div>
            <div className="space-y-1">
              {links.map((l) => (
                <div key={l.caseId} className="flex items-center gap-2 text-xs">
                  <span className="font-mono text-[10px] text-ink-500">{l.caseId}</span>
                  <span className="flex-1 truncate">{l.title}</span>
                  <Btn v="ghost" size="sm" onClick={() => void unlink(l.caseId)}>解除</Btn>
                </div>
              ))}
              {links.length === 0 && <div className="text-[11px] text-ink-400">尚未关联：关联后，这些方法被改动时用例会进入回归推荐。</div>}
            </div>
            <div className="mt-2 flex items-center gap-2">
              <Select className="flex-1" opts={["", ...cases.map((c) => `${c.id} · ${c.title}`)]} value=""
                onChange={(e) => setCaseId(e.target.value.split(" · ")[0])} />
              <Btn v="ghost" disabled={!caseId} onClick={() => void link()}>关联</Btn>
            </div>
          </div>

          <div className="text-[10px] text-ink-400">
            「有直接测试」= 测试代码按名引用了该方法；「仅间接走到」= 沿调用关系三层内可达（静态估算，不执行代码）。
          </div>
        </div>
      )}
    </DetailDrawer>
  );
}