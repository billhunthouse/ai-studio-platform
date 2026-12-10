import { useNavigate } from "react-router-dom";
import type { Requirement } from "@/api/types";
import { useApp } from "@/store/app";
import { PrototypeRenderer } from "@/components/business";
import { Btn, Card } from "@/components/ui";

/** 原型图区块：AI 设计生成的原型（有原型时才渲染），提供「作为用例输入」联动入口 */
export function PrototypeSection({ req }: { req: Requirement }) {
  const { projectId } = useApp();
  const navigate = useNavigate();
  if (!req.prototype?.pages?.length) return null;
  return (
    <Card
      title="原型图"
      extra={
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">{req.prototype.pages.length} 个页面</span>
          <Btn
            size="sm"
            onClick={() => navigate(`/project/${projectId}/testcases/generate?requirement=${encodeURIComponent(req.id)}&source=${encodeURIComponent("原型图")}`)}
          >
            作为用例输入
          </Btn>
        </div>
      }
    >
      <PrototypeRenderer prototype={req.prototype} />
    </Card>
  );
}
