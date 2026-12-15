import { useState } from "react";
import { knowledgeApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Select, Tag } from "@/components/ui";

type WeKnoraStatus = {
  connected: boolean;
  baseUrl: string;
  latencyMs: number;
  knowledgeBases: { id: string; name: string; type: string }[];
  error: string;
};

type WeKnoraHit = {
  title: string;
  content: string;
  score: number;
  source: string;
};

export function WeKnora() {
  const { toast, projectId } = useApp();
  const { data, reload } = useAsync<WeKnoraStatus>(
    () => knowledgeApi.weknoraStatus(),
    [],
    { connected: false, baseUrl: "", latencyMs: 0, knowledgeBases: [], error: "" },
  );
  const [query, setQuery] = useState("");
  const [topK, setTopK] = useState(5);
  const [hits, setHits] = useState<WeKnoraHit[]>([]);
  const [searching, setSearching] = useState(false);
  const [syncing, setSyncing] = useState(false);

  const runSearch = async () => {
    if (!query.trim()) {
      toast("请输入检索问题");
      return;
    }
    setSearching(true);
    try {
      setHits(await knowledgeApi.weknoraSearch(query.trim(), topK));
    } catch (error) {
      toast(`检索失败：${(error as Error).message}`);
    } finally {
      setSearching(false);
    }
  };

  const runSync = async () => {
    setSyncing(true);
    try {
      const result = await knowledgeApi.weknoraSync("", projectId || "");
      toast(`同步完成：${result.docs} 篇文档 / ${result.chunks} 个切片`);
      reload();
    } catch (error) {
      toast(`同步失败：${(error as Error).message}`);
    } finally {
      setSyncing(false);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="WeKnora 知识源" extra={<Btn v="ghost" onClick={reload}>刷新状态</Btn>}>
        <div className="grid grid-cols-3 gap-4">
          <div>
            <div className="text-xs text-ink-500">连接状态</div>
            <div className="mt-1"><Tag t={data.connected ? "正常" : "异常"} /></div>
          </div>
          <div>
            <div className="text-xs text-ink-500">服务地址</div>
            <code className="text-[11px]">{data.baseUrl || "-"}</code>
          </div>
          <div>
            <div className="text-xs text-ink-500">响应延迟</div>
            <div className="text-lg font-semibold mt-1">{data.latencyMs || "-"}ms</div>
          </div>
        </div>
        {data.error && <div className="mt-3 text-xs text-red-500">{data.error}</div>}
        <div className="mt-4 flex flex-wrap gap-2">
          {data.knowledgeBases.map((kb) => (
            <div key={kb.id} className="border border-line rounded px-3 py-2 text-xs">
              <div className="font-medium">{kb.name}</div>
              <div className="text-ink-500 mt-1">{kb.type} · {kb.id.slice(0, 12)}</div>
            </div>
          ))}
          {data.connected && data.knowledgeBases.length === 0 && <Empty text="暂无知识库" />}
        </div>
        <div className="mt-4"><Btn onClick={runSync} disabled={syncing || !data.connected}>{syncing ? "同步中…" : "同步知识库到本平台"}</Btn></div>
      </Card>

      <Card title="WeKnora 检索（AI 智能浏览器知识源）">
        <div className="flex gap-2">
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter") void runSearch(); }}
            placeholder="输入问题，例如：缺陷严重级别有哪些？"
          />
          <Select
            value={String(topK)}
            onChange={(e) => setTopK(Number(e.target.value))}
            opts={[3, 5, 10].map((n) => ({ value: String(n), label: `Top ${n}` }))}
          />
          <Btn onClick={runSearch} disabled={searching}>{searching ? "检索中…" : "检索"}</Btn>
        </div>
        <div className="mt-4 space-y-3">
          {hits.map((hit, idx) => (
            <div key={`${hit.title}-${idx}`} className="border border-line rounded p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-medium">{hit.title || "未命名文档"}</span>
                <Tag t={hit.source} />
              </div>
              <div className="text-xs text-ink-600 mt-2 whitespace-pre-wrap">{hit.content}</div>
              <div className="text-[11px] text-ink-500 mt-2">score: {hit.score}</div>
            </div>
          ))}
          {hits.length === 0 && <Empty text="输入问题开始检索 WeKnora 知识库" />}
        </div>
      </Card>
    </div>
  );
}
