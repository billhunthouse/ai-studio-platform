import { useEffect, useState } from "react";
import { dataFactoryApi } from "@/api";
import type { ApiSuite, LedgerEnv } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select } from "@/components/ui";

export interface SuiteRunOptions {
  envId: string;
  timeoutSeconds: number;
  retries: number;
}

/** 执行套件：选择环境、超时与重试次数。 */
export function SuiteRunModal({ suite, open, onClose, onStart }: {
  suite: ApiSuite | null;
  open: boolean;
  onClose: () => void;
  onStart: (options: SuiteRunOptions) => void;
}) {
  const { toast } = useApp();
  const [envs, setEnvs] = useState<LedgerEnv[]>([]);
  const [envId, setEnvId] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("300");
  const [retries, setRetries] = useState("0");

  useEffect(() => {
    if (!open) return;
    setEnvId("");
    dataFactoryApi.environments().then((list) => {
      setEnvs(list);
      setEnvId(list[0]?.id ?? "");
    }).catch(() => toast("环境台账加载失败，将使用项目默认环境"));
  }, [open, toast]);

  return (
    <Modal open={open} title="执行测试套件" onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn disabled={!suite} onClick={() => onStart({
          envId, timeoutSeconds: Math.max(0, Number(timeoutSeconds) || 0),
          retries: Math.max(0, Number(retries) || 0),
        })}>确认执行</Btn>
      </>}>
      <div className="space-y-3">
        <div className="rounded-lg bg-ink-50 px-3 py-2 text-[12px]">
          <div className="font-medium text-ink-800">{suite?.name}</div>
          <div className="mt-0.5 text-[11px] text-ink-500">用例数量：{suite?.caseIds?.length || suite?.count || 0} 个</div>
        </div>
        <Field label="测试环境">
          <Select className="w-full" opts={envs.map((env) => `${env.name} · ${env.baseUrl}`)}
            value={envs.find((env) => env.id === envId) ? `${envs.find((env) => env.id === envId)!.name} · ${envs.find((env) => env.id === envId)!.baseUrl}` : "项目默认环境"}
            onChange={(e) => setEnvId(envs.find((env) => `${env.name} · ${env.baseUrl}` === e.target.value)?.id ?? "")} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="超时时间（秒）"><Input className="w-full" value={timeoutSeconds} onChange={(e) => setTimeoutSeconds(e.target.value)} /></Field>
          <Field label="重试次数"><Input className="w-full" value={retries} onChange={(e) => setRetries(e.target.value)} /></Field>
        </div>
        <div className="text-[10px] text-ink-400">超时与重试按单条用例生效；执行进度在全局任务悬浮窗可见。</div>
      </div>
    </Modal>
  );
}
