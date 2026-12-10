import { knowledgeApi } from "@/api";
import { useAsync } from "@/hooks/useAsync";
import { Card } from "@/components/ui";
import { ContradictionPanel } from "./knowledge/ContradictionPanel";

/** 矛盾检测页（批次 6）：知识库内相互冲突的片段对 */
export function Contradictions() {
  const { data: kbs, loading } = useAsync(() => knowledgeApi.list(), [], []);
  if (loading) return <Card><div className="grid h-40 place-items-center text-xs text-ink-500">加载知识库…</div></Card>;
  if (kbs.length === 0) {
    return (
      <Card>
        <div className="grid h-40 place-items-center text-xs text-ink-500">
          还没有知识库，请先在「知识库列表」新建并上传文档后再做检测。
        </div>
      </Card>
    );
  }
  return <ContradictionPanel kbs={kbs.map((k) => ({ id: k.id, name: k.name }))} />;
}
