import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { knowledgeApi } from "@/api";
import type { RecallHit } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Field, Input, Select, Switch, Tag } from "@/components/ui";

export function Recall() {
  const [params] = useSearchParams();
  const [q, setQ] = useState("优惠券叠加规则");
  const [method, setMethod] = useState("混合检索");
  const [topK, setTopK] = useState("5");
  const [rerank, setRerank] = useState(true);
  const [hits, setHits] = useState<RecallHit[]>([]);
  const [busy, setBusy] = useState(false);
  const { toast } = useApp();

  const test = async () => {
    if (!q.trim()) { toast("请输入查询内容"); return; }
    setBusy(true);
    try {
      const result = await knowledgeApi.recall(q, Number(topK) || 5, method === "混合检索" ? "hybrid" : "keyword", rerank && method === "混合检索", params.get("kb") ?? undefined);
      setHits(result); toast(`实际召回 ${result.length} 条结果`);
    } catch (error) { setHits([]); toast(error instanceof Error ? error.message : "检索失败"); }
    finally { setBusy(false); }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
      <Card title="召回参数">
        <div className="space-y-3 text-xs">
          <Field label="查询内容"><Input value={q} onChange={(e) => setQ(e.target.value)} className="w-full" /></Field>
          <Field label="检索方式"><Select opts={["混合检索", "关键词检索"]} className="w-full" value={method} onChange={(e) => setMethod(e.target.value)} /></Field>
          <Field label="Top K"><Input value={topK} onChange={(e) => setTopK(e.target.value)} className="w-full" /></Field>
          <div className="flex items-center justify-between">
            <span className="text-ink-600">Rerank 重排序</span>
            <Switch checked={rerank} onChange={setRerank} label="重排序" />
          </div>
          <Btn onClick={test} disabled={busy} className="w-full">{busy ? "检索中…" : "测试召回"}</Btn>
          <div className="text-[11px] text-ink-500 leading-relaxed">混合检索需要已建立的本地向量索引；重排序会真实调用本地模型。服务不可用时显示失败。</div>
        </div>
      </Card>

      <Card title={`召回结果${hits.length ? `（${hits.length}）` : ""}`} className="lg:col-span-2">
        {hits.length === 0 ? (
          <div className="h-48 grid place-items-center text-xs text-ink-500">输入查询后点击测试</div>
        ) : (
          hits.map((h) => (
            <div key={h.id} className="border rounded-md p-3 mb-2 text-xs">
              <div className="flex justify-between mb-1">
                <span className="text-ink-500">{h.doc} · 段落 {h.chunkIndex}</span>
                <Tag t={`${h.scoreType === "reciprocal-rank-fusion" ? "融合排序分" : "词法匹配分"} ${h.score.toFixed(4)}`} c="blue" />
              </div>
              <div className="text-ink-700 leading-relaxed">{h.content}</div>
            </div>
          ))
        )}
      </Card>
    </div>
  );
}
