import { useEffect, useState } from "react";
import type { CoverageDataDependency, CoverageEnvVar, CoverageTarget } from "@/api/types";
import type { CoverageTargetInput } from "@/api/coverage";
import { Btn, Field, Input, Modal, Select, Switch, Textarea } from "@/components/ui";
import { DataDependenciesEditor } from "./DataDependenciesEditor";

const EMPTY: CoverageTargetInput = {
  name: "", service: "", repoId: "", language: "python",
  dockerfile: "Dockerfile", context: ".", startCommand: ["python", "app.py"],
  containerPort: 8080, healthPath: "/health", readyTimeoutSeconds: 300, buildTimeoutSeconds: 600,
  sourceRoot: "/app", classFilesPath: "", env: [], dataDependencies: [], enabled: false,
};

function fromTarget(target: CoverageTarget | null): CoverageTargetInput {
  if (!target) return { ...EMPTY, env: [], dataDependencies: [], startCommand: [...EMPTY.startCommand] };
  return {
    name: target.name, service: target.service, repoId: target.repoId, language: target.language,
    dockerfile: target.dockerfile, context: target.context, startCommand: [...target.startCommand],
    containerPort: target.containerPort, healthPath: target.healthPath,
    readyTimeoutSeconds: target.readyTimeoutSeconds, buildTimeoutSeconds: target.buildTimeoutSeconds,
    sourceRoot: target.sourceRoot, classFilesPath: target.classFilesPath,
    env: (target.env ?? []).map((item) => ({ key: item.key, value: item.value, secret: item.secret })),
    dataDependencies: (target.dataDependencies ?? []).map((item) => ({ ...item })),
    enabled: target.enabled,
  };
}

/** 新建/编辑隔离覆盖率服务。 */
export function CoverageTargetModal({ open, target, repos, onClose, onSave }: {
  open: boolean;
  target: CoverageTarget | null;
  repos: Array<{ id: string; name: string; status: string }>;
  onClose: () => void;
  onSave: (input: CoverageTargetInput) => Promise<void> | void;
}) {
  const [form, setForm] = useState<CoverageTargetInput>(fromTarget(target));
  const [command, setCommand] = useState((target?.startCommand ?? EMPTY.startCommand).join("\n"));
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!open) return;
    setForm(fromTarget(target));
    setCommand((target?.startCommand ?? EMPTY.startCommand).join("\n"));
  }, [open, target]);
  const patch = (next: Partial<CoverageTargetInput>) => setForm((current) => ({ ...current, ...next }));
  const env = form.env;
  const patchEnv = (index: number, next: Partial<CoverageEnvVar>) =>
    patch({ env: env.map((item, i) => (i === index ? { ...item, ...next } : item)) });
  const save = async () => {
    setBusy(true);
    try {
      await onSave({ ...form, startCommand: command.split("\n").map((s) => s.trim()).filter(Boolean) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={open} title={target ? "编辑隔离服务" : "新建隔离服务"} onClose={onClose} width="max-w-3xl"
      footer={<><Btn v="ghost" onClick={onClose}>取消</Btn><Btn loading={busy} onClick={() => void save()}>保存</Btn></>}>
      <div className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="服务名称"><Input className="w-full" value={form.name} onChange={(e) => patch({ name: e.target.value })} /></Field>
          <Field label="所属服务（接口 service）"><Input className="w-full" value={form.service} onChange={(e) => patch({ service: e.target.value })} /></Field>
          <Field label="代码仓库">
            <Select className="w-full" opts={repos.map((repo) => `${repo.name}${repo.status === "已就绪" ? "" : `（${repo.status}）`}`)}
              value={repos.find((repo) => repo.id === form.repoId)?.name ?? ""}
              onChange={(e) => patch({ repoId: repos.find((repo) => repo.name === e.target.value)?.id ?? "" })} />
          </Field>
          <Field label="语言">
            <Select className="w-full" opts={["Python", "Java"]} value={form.language === "java" ? "Java" : "Python"}
              onChange={(e) => patch({ language: e.target.value === "Java" ? "java" : "python" })} />
          </Field>
          <Field label="Dockerfile（仓库内）"><Input className="w-full" value={form.dockerfile} onChange={(e) => patch({ dockerfile: e.target.value })} /></Field>
          <Field label="构建上下文（仓库内）"><Input className="w-full" value={form.context} onChange={(e) => patch({ context: e.target.value })} /></Field>
          <Field label="容器端口"><Input className="w-full" type="number" value={form.containerPort} onChange={(e) => patch({ containerPort: Number(e.target.value) || 0 })} /></Field>
          <Field label="健康检查路径"><Input className="w-full" value={form.healthPath} onChange={(e) => patch({ healthPath: e.target.value })} /></Field>
          <Field label="启动超时（秒）"><Input className="w-full" type="number" value={form.readyTimeoutSeconds} onChange={(e) => patch({ readyTimeoutSeconds: Number(e.target.value) || 0 })} /></Field>
          <Field label="构建超时（秒）"><Input className="w-full" type="number" value={form.buildTimeoutSeconds} onChange={(e) => patch({ buildTimeoutSeconds: Number(e.target.value) || 0 })} /></Field>
          <Field label="容器内源码根目录" hint="Python 覆盖范围；例如 /app"><Input className="w-full" value={form.sourceRoot} onChange={(e) => patch({ sourceRoot: e.target.value })} /></Field>
          <Field label="容器内类文件目录" hint="Java 必填；例如 /app/classes"><Input className="w-full" disabled={form.language !== "java"} value={form.classFilesPath} onChange={(e) => patch({ classFilesPath: e.target.value })} /></Field>
        </div>
        <Field label="启动命令（一行一个参数）" hint="平台按参数数组执行，不拼 shell；Python 会自动套 coverage run。">
          <Textarea className="w-full font-mono text-[12px]" rows={3} value={command} onChange={(e) => setCommand(e.target.value)} />
        </Field>
        <div className="flex items-center gap-2 text-[12px]">
          <Switch checked={form.enabled} onChange={(enabled) => patch({ enabled })} label="启用隔离服务" />
          <span>启用后允许发起覆盖率运行</span>
        </div>
        <div>
          <div className="mb-1.5 flex items-center justify-between text-[12px] font-medium text-ink-600">
            <span>服务环境变量</span><Btn v="ghost" size="sm" onClick={() => patch({ env: [...env, { key: "", value: "", secret: false }] })}>+ 添加</Btn>
          </div>
          <div className="space-y-2">
            {env.map((item, index) => (
              <div key={index} className="grid gap-2 sm:grid-cols-[1fr_1.4fr_auto_auto]">
                <Input aria-label="变量名" value={item.key} placeholder="KEY" onChange={(e) => patchEnv(index, { key: e.target.value })} />
                <Input aria-label="变量值" value={item.value} placeholder={item.secret ? "留空保持原值" : "VALUE"} onChange={(e) => patchEnv(index, { value: e.target.value })} />
                <label className="flex items-center gap-1 text-[11px] text-ink-500"><input type="checkbox" checked={item.secret} onChange={(e) => patchEnv(index, { secret: e.target.checked })} />密钥</label>
                <Btn v="danger" size="sm" onClick={() => patch({ env: env.filter((_, i) => i !== index) })}>移除</Btn>
              </div>
            ))}
          </div>
          <div className="mt-1 text-[10px] text-ink-400">可用 {`\${deps.<id>.url}`}、{`\${deps.<id>.host}`}、{`\${deps.<id>.port}`} 等占位符引用临时依赖。</div>
        </div>
        <Field label="临时数据依赖" hint="每次运行独立启动；认证种子/初始化 SQL 需放在仓库内。">
          <DataDependenciesEditor value={form.dataDependencies as CoverageDataDependency[]}
            onChange={(dataDependencies) => patch({ dataDependencies })} />
        </Field>
      </div>
    </Modal>
  );
}
