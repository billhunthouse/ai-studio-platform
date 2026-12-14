import type { RuntimeRun } from "@/api/types";
import { Tag } from "@/components/ui";

const object = (value: unknown): Record<string, unknown> =>
  value !== null && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : {};
const text = (value: unknown) => typeof value === "string" ? value : "缺少信息";
const capabilityNames: Record<string, string> = { api: "API", web: "浏览器", performance: "性能", security: "脚本安全", visual: "视觉比较" };

export function RuntimeApprovalSummary({ run }: { run: RuntimeRun }) {
  const artifact = run.artifacts?.find(a => a.name === "execution-manifest.json");
  if (!artifact) return <p role="alert" className="text-sm text-rose-700">缺少完整执行清单，请创建新运行。</p>;
  const manifest = artifact.content;
  const environment = object(manifest.environment);
  const capabilities = Array.isArray(manifest.capabilities) ? manifest.capabilities.filter((c): c is string => typeof c === "string") : [];
  return <section aria-label="本次执行范围" className="space-y-3 rounded-lg border border-line bg-ink-50 p-4 text-sm">
    <div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold">本次执行范围</h3>
      <Tag t={manifest.allowWrites === true ? "允许业务写入" : manifest.allowWrites === false ? "仅允许只读用例" : "写入权限未声明"} c={manifest.allowWrites === true ? "red" : manifest.allowWrites === false ? "green" : "amber"} />
      {capabilities.map(c => <Tag key={c} t={capabilityNames[c] ?? c} />)}
    </div>
    <dl className="grid gap-3 sm:grid-cols-2">
      <div><dt className="text-xs text-ink-500">API 目标</dt><dd className="break-all">{text(environment.apiUrl)}</dd></div>
      <div><dt className="text-xs text-ink-500">网页目标</dt><dd className="break-all">{text(environment.webUrl)}</dd></div>
    </dl>
    <div className="grid gap-3 sm:grid-cols-2">
      <div><p className="mb-1 text-xs text-ink-500">审批后不得修改的脚本</p>
        {Object.entries(object(manifest.scripts)).map(([name, hash]) => <p key={name} className="break-all" title={text(hash)}>{name} · <span className="font-mono text-xs">{text(hash).slice(0, 12)}</span></p>)}
      </div>
      <div><p className="mb-1 text-xs text-ink-500">固定执行镜像</p>
        {Object.entries(object(manifest.executors)).map(([kind, value]) => {
          const executor = object(value);
          return <p key={kind} className="break-all" title={text(executor.imageId)}>{text(executor.image)} · <span className="font-mono text-xs">{text(executor.imageId).slice(0, 19)}</span></p>;
        })}
      </div>
    </div>
    <p className="break-all text-xs text-ink-500">清单 SHA-256：{artifact.sha256}</p>
    <p className="text-xs text-ink-600">审批绑定这份清单。完整镜像、代理与工具版本可在下方 execution-manifest.json 中核对；重新生成内容需要新审批。</p>
  </section>;
}
