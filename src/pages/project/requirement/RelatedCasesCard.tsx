import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { testcasesApi } from "@/api";
import type { TestCase } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Icon, Modal, Tag } from "@/components/ui";

/** 关联测试用例：列表 + 统一生成入口（生成前人工确认） */
export function RelatedCasesCard({
  requirementId,
  cases,
  onGenerated,
}: {
  requirementId: string;
  cases: TestCase[];
  onGenerated: () => void;
}) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [running, setRunning] = useState(false);

  /** 确认后生成：草稿进入待评审，人工评审后入库 */
  const generate = async () => {
    setRunning(true);
    try {
      const r = await testcasesApi.agentGenerate({ requirementId });
      setConfirmOpen(false);
      onGenerated();
      toast(r.message || "用例草稿已生成，请到「用例评审」确认后入库");
    } catch (e) {
      toast(e instanceof Error ? e.message : "生成失败");
    } finally {
      setRunning(false);
    }
  };

  return (
    <Card className="h-fit" title="关联测试用例"
      extra={<span className="text-[10px] text-ink-400">{cases.length} 条</span>}>
      {cases.length > 0 ? (
        <div className="max-h-32 space-y-0.5 overflow-auto">
          {cases.map((c) => (
            <button key={c.id} onClick={() => navigate(`/project/${projectId}/testcases?case=${encodeURIComponent(c.id)}`)}
              className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left text-[11px] hover:bg-ink-50">
              <span className="font-mono text-[10px] text-ink-400">{c.id}</span>
              <span className="min-w-0 flex-1 truncate text-ink-600">{c.title}</span>
              <Tag t={c.type} c={c.type === "异常" ? "red" : "blue"} dot={false} />
            </button>
          ))}
        </div>
      ) : (
        <div className="rounded-lg border border-amber-200 bg-amber-50/40 px-2.5 py-2 text-[10px] leading-4 text-amber-700">
          暂无用例。可点击下方按钮生成用例草稿，评审确认后入库。
        </div>
      )}
      <Btn size="sm" className="mt-2 w-full" onClick={() => setConfirmOpen(true)}>
        <Icon name="sparkles" size={13} />
        生成测试用例
      </Btn>

      {/* 合并入口：原「基于需求生成」与「基于 AGENT 生成」重叠，统一为确认后生成 */}
      <Modal open={confirmOpen} title="生成测试用例" onClose={() => setConfirmOpen(false)} width="max-w-md"
        footer={<><Btn v="ghost" onClick={() => setConfirmOpen(false)}>取消</Btn><Btn loading={running} onClick={() => void generate()}>确认生成</Btn></>}>
        <div className="space-y-2 text-xs leading-5 text-ink-600">
          <p>将基于该需求的 PRD、接口契约与状态机，按等价类 / 边界值 / 状态迁移等七类方法生成用例草稿。</p>
          <p>草稿生成后进入「用例评审」，需人工确认后才会入库。确认开始生成？</p>
        </div>
      </Modal>
    </Card>
  );
}
