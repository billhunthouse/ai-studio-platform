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
  concurrency: number;
  executionMode: "native" | "pytest-xdist";
}

const CONCURRENCY_OPTIONS = [1, 2, 4, 8];
const EXECUTION_MODES = [
  { label: "原生并发（默认）", value: "native" },
  { label: "pytest-xdist（进程级并行）", value: "pytest-xdist" },
];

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
  const [concurrency, setConcurrency] = useState("4");
  const [executionMode, setExecutionMode] = useState<"native" | "pytest-xdist">("native");
  const enabled = targets.filter((item) => item.enabled);
  useEffect(() => {
    if (!open) return;
    setTargetId(enabled[0]?.id ?? "");
    setEnvId("");
    setConcurrency("4");
    setExecutionMode("native");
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
          concurrency: Math.max(1, Math.min(8, Number(concurrency) || 4)),
          executionMode,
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
          <Field label="并发数" hint="仅 API 用例并行；默认 4，场景步骤保持串行">
            <Select className="w-full" value={concurrency}
              opts={CONCURRENCY_OPTIONS.map((value) => ({ label: value === 1 ? "1（串行）" : String(value), value: String(value) }))}
              onChange={(e) => setConcurrency(e.target.value)} />
          </Field>
          <Field label="执行模式" hint="pytest-xdist 需安装对应依赖；每条用例生成独立临时 pytest 文件">
            <Select className="w-full" value={executionMode}
              opts={EXECUTION_MODES}
              onChange={(e) => setExecutionMode(e.target.value as "native" | "pytest-xdist")} />
          </Field>
        </div>
        <div className="text-[10px] text-ink-400">并发执行可能让有状态写接口互相影响；如出现数据冲突可降低并发数或改为串行。</div>
      </div>
    </Modal>
  );
}
