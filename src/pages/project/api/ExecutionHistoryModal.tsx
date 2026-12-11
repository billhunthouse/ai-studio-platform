import { useState } from "react";
import type { ApiExecution } from "@/api/types";
import { Btn, Modal } from "@/components/ui";
import { ExecutionDetailDrawer } from "./ExecutionDetailDrawer";
import { ExecutionHistory } from "./ExecutionHistory";

/** 实体执行记录弹窗：列表 + 只读报告详情。 */
export function ExecutionHistoryModal({ open, title = "执行记录", caseId, scenarioId, suiteId, onClose }: {
  open: boolean;
  title?: string;
  caseId?: string;
  scenarioId?: string;
  suiteId?: string;
  onClose: () => void;
}) {
  const [report, setReport] = useState<ApiExecution | null>(null);
  return (
    <>
      <Modal open={open} title={title} onClose={onClose} width="max-w-2xl"
        footer={<Btn v="ghost" onClick={onClose}>关闭</Btn>}>
        <ExecutionHistory caseId={caseId} scenarioId={scenarioId} suiteId={suiteId}
          limit={30} title="全部执行记录" onSelect={setReport} />
      </Modal>
      <ExecutionDetailDrawer report={report} open={!!report} onClose={() => setReport(null)} readOnly />
    </>
  );
}
