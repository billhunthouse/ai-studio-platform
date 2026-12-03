import type { Requirement } from "@/api/types";
import { PrototypeRenderer } from "@/components/business";
import { Card } from "@/components/ui";

/** 原型图区块：AI 设计生成的原型（有原型时才渲染） */
export function PrototypeSection({ req }: { req: Requirement }) {
  if (!req.prototype?.pages?.length) return null;
  return (
    <Card title="原型图" extra={<span className="text-[10px] text-ink-400">{req.prototype.pages.length} 个页面</span>}>
      <PrototypeRenderer prototype={req.prototype} />
    </Card>
  );
}
