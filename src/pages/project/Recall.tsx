import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { knowledgeApi } from "@/api";
import type { RecallHit } from "@/api/types";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Switch, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";
import { EvalSetPanel } from "./knowledge/EvalSetPanel";

/** 召回与评测：真实即席召回 + 可重复运行的评测集。 */
export function Recall() {
  const [params] = useSearchParams();
  const [tab, setTab] = useState<"ad-hoc" | "evalset">("ad-hoc");
  const { projectId, toast } = useApp();
  const { data: kbs } = useAsync(() => knowledgeApi.list(), [projectId], []);
  const [q, setQ] = useState("优惠券叠加规则");
  const [method, setMethod] = useState("混合检索");
  const [topK, setTopK] = useState("5");
  const [rerank, setRerank] = useState(true);
  const [hits, setHits] = useState<RecallHit[]>([]);
  const [busy, setBusy] = useState(false);

  const test = async () => {
    if (!q.trim()) { toast("请输入查询内容"); return; }
    setBusy(true);
    try {
      const result = await knowledgeApi.recall(
        q,
        Number(topK) || 5,
        method === "混合检索" ? "hybrid" : "keyword",
        rerank && method === "混合检索",
        params.get("kb") ?? undefined,
      );
      setHits(result);
      toast(`实际召回 ${result.length} 条结果`);
    } catch (error) {
      setHits([]);
      toast(error instanceof Error ? error.message : "检索失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2">
        {([["ad-hoc", "即席召回"], ["evalset", "评测集"]] as const).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cx(
              "rounded-full border px-3 py-1 text-[12px] font-medium",
              tab === key ? "border-brand-500 bg-brand-50 text-brand-600" : "border-ink-300 text-ink-600 hover:border-brand-500",
            )}
          >
            {label}
          </button>
        ))}
        <span className="text-[11px] text-ink-400">
          {tab === "ad-hoc" ? "问一句看真实结果，适合调试单条查询" : "用固定题目重复运行，比较检索效果变化"}
        </span>
      </div>

      {tab === "evalset" ? (
        <EvalSetPanel kbs={(kbs ?? []).map((kb) => ({ id: kb.id, name: kb.name }))} />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Card title="召回参数">
            <div className="space-y-3 text-xs">
              <Field label="查询内容"><Input value={q} onChange={(event) => setQ(event.target.value)} className="w-full" /></Field>
              <Field label="检索方式"><Select opts={["混合检索", "关键词检索"]} className="w-full" value={method} onChange={(event) => setMethod(event.target.value)} /></Field>
              <Field label="Top K"><Input value={topK} onChange={(event) => setTopK(event.target.value)} className="w-full" /></Field>
              <div className="flex items-center justify-between">
                <span className="text-ink-600">Rerank 重排序</span>
                <Switch checked={rerank} onChange={setRerank} label="重排序" />
              </div>
              <Btn onClick={test} disabled={busy} className="w-full">{busy ? "检索中…" : "测试召回"}</Btn>
              <div className="text-[11px] leading-relaxed text-ink-500">混合检索需要已发布的向量索引；重排序会真实调用模型。服务不可用、索引未发布或来源变化时会显示失败，不降级冒充语义检索。</div>
            </div>
          </Card>

          <Card title={`召回结果${hits.length ? `（${hits.length}）` : ""}`} className="lg:col-span-2">
            {hits.length === 0 ? (
              <div className="grid h-48 place-items-center text-xs text-ink-500">输入查询后点击测试</div>
            ) : (
              hits.map((hit) => (
                <div key={hit.id} className="mb-2 rounded-md border p-3 text-xs">
                  <div className="mb-1 flex justify-between gap-3">
                    <span className="text-ink-500">{hit.doc} · 段落 {hit.chunkIndex}</span>
                    <Tag t={`${hit.scoreType === "reciprocal-rank-fusion" ? "融合排序分" : "词法匹配分"} ${hit.score.toFixed(4)}`} c="blue" />
                  </div>
                  <div className="leading-relaxed text-ink-700">{hit.content}</div>
                </div>
              ))
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
