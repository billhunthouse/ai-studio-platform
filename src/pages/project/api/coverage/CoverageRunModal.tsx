import { useEffect, useState } from "react";
import { dataFactoryApi } from "@/api";
import type { CoverageTarget, LedgerEnv } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select } from "@/components/ui";

export interface CoverageRunOptions {
  targetId: string;
  envId: string;
  timeoutSeconds: number;
  retries: number;
}

/** 覆盖率运行参数：选目标隔离服务、环境与超时；scope 由调用方决定。 */
export function CoverageRunModal({ open, targets, scope, onClose, onStart }: {
  open: boolean;
  targets: CoverageTarget[];
  scope: "full" | "partial";
  onClose: () => void;
  onStart: (options: CoverageRunOptions) => void;
}) {
  const { toast } = useApp();
  const [envs, setEnvs] = useState<LedgerEnv[]>([]);
  const [targetId, setTargetId] = useState("");
  const [envId, setEnvId] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("300");
  const [retries, setRetries] = useState("0");
  const enabled = targets.filter((item) => item.enabled);
  useEffect(() => {
    if (!open) return;
    setTargetId(enabled[0]?.id ?? "");
    setEnvId("");
    dataFactoryApi.environments().then((list) => {
      setEnvs(list);
      setEnvId(list[0]?.id ?? "");
    }).catch(() => toast("环境台账加载失败，将使用项目默认环境"));
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Modal open={open} title={scope === "full" ? "全量覆盖率运行" : "对选中用例做覆盖率运行"} onClose={onClose}
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn disabled={!targetId} onClick={() => onStart({
          targetId, envId, timeoutSeconds: Math.max(0, Number(timeoutSeconds) || 0),
          retries: Math.max(0, Number(retries) || 0),
        })}>确认运行</Btn>
      </>}>
      <div className="space-y-3">
        <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[11px] text-amber-700">
          {scope === "full" ? "执行全部未归档 API 用例，成功后更新工程基线。" : "只执行选中的 API 用例，不更新工程基线。"}
          平台会构建并启动隔离服务与临时数据依赖，运行结束后清理。
        </div>
        <Field label="隔离服务">
          <Select className="w-full"
            opts={enabled.map((target) => ({ label: `${target.name} · ${target.service}`, value: target.id }))}
            value={targetId}
            onChange={(e) => setTargetId(e.target.value)} />
        </Field>
        {enabled.length === 0 && <div className="text-[11px] text-rose-600">没有已启用的隔离服务，请先在“代码覆盖率”页配置并启用。</div>}
        <Field label="鉴权环境" hint="只使用该环境的登录凭证；数据连接会被替换为本次临时依赖。">
          <Select className="w-full"
            opts={[{ label: "项目默认环境", value: "" },
              ...envs.map((env) => ({ label: `${env.name} · ${env.baseUrl}`, value: env.id }))]}
            value={envId}
            onChange={(e) => setEnvId(e.target.value)} />
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="单用例超时（秒）"><Input className="w-full" value={timeoutSeconds} onChange={(e) => setTimeoutSeconds(e.target.value)} /></Field>
          <Field label="重试次数"><Input className="w-full" value={retries} onChange={(e) => setRetries(e.target.value)} /></Field>
        </div>
      </div>
    </Modal>
  );
}
