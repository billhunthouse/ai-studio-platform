import type { Requirement } from "@/api/types";
import { MonacoEditor } from "@/components/business";
import { Card } from "@/components/ui";

/** 接口设计区块：AI 生成的 OpenAPI YAML（只读，有内容时才渲染） */
export function ApiDesignSection({ req }: { req: Requirement }) {
  if (!req.apiYaml?.trim()) return null;
  return (
    <Card title="接口设计（OpenAPI）" extra={<span className="text-[10px] text-ink-400">只读 · 自动生成</span>}>
      <MonacoEditor value={req.apiYaml} language="yaml" readOnly height={360} />
    </Card>
  );
}
