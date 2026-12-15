import { useEffect, useMemo, useSyncExternalStore } from "react";
import { requirementApprovalApi } from "@/api/requirements";
import { ApprovalController } from "./approvalState";

export function useRequirementApproval(pid: string, requirementId: string) {
  const controller = useMemo(() => new ApprovalController(requirementApprovalApi(pid, requirementId), requirementId), [pid, requirementId]);
  const state = useSyncExternalStore(controller.subscribe, controller.snapshot, controller.snapshot);
  useEffect(() => {
    controller.activate();
    void controller.load();
    return () => controller.dispose();
  }, [controller]);
  return { state, controller };
}
