import type { ImpactResult } from "@/api/types";
import { Table, Tag } from "@/components/ui";

/** 跨仓库联动区块：跨系统调用方 / 前端调用点 / 前端调用的后端接口（对照代码分析手册第 4 章） */
export function ImpactLinkageSections({ result }: { result: ImpactResult }) {
  return (
    <>
      {(result.crossSystemCallers ?? []).length > 0 && (
        <div className="mb-4 rounded-lg border border-sky-200 bg-sky-50/50 p-3">
          <div className="mb-1.5 text-xs font-medium text-sky-700">
            跨系统联动：其他后端服务调用了受影响接口（{result.crossSystemCallers!.length}）
          </div>
          <Table
            cols={["调用方系统", "调用位置", "被调接口"]}
            rows={result.crossSystemCallers!.map((l) => [
              l.fromSystem || l.fromRepo,
              <span key="f" className="font-mono text-[10px]">{l.fromFile}（{l.literal}）</span>,
              `${l.method} ${l.path}`,
            ])}
          />
        </div>
      )}

      {(result.frontendImpacts ?? []).length > 0 && (
        <div className="mb-4 rounded-lg border border-violet-200 bg-violet-50/50 p-3">
          <div className="mb-1.5 text-xs font-medium text-violet-700">
            前端联动：调用受影响接口的前端文件（{result.frontendImpacts!.length}）
          </div>
          <Table
            cols={["前端系统", "文件", "调用接口"]}
            rows={result.frontendImpacts!.map((l) => [
              l.fromSystem || l.fromRepo,
              <span key="f" className="font-mono text-[10px]">{l.fromFile}</span>,
              `${l.method} ${l.path}`,
            ])}
          />
        </div>
      )}

      {(result.calledApis ?? []).length > 0 && (
        <div className="mb-4 rounded-lg border border-amber-200 bg-amber-50/50 p-3">
          <div className="mb-1.5 text-xs font-medium text-amber-700">
            该前端仓库调用的后端接口（建议一并回归，{result.calledApis!.length}）
          </div>
          <Table
            cols={["接口", "所属系统", "命中位置"]}
            rows={result.calledApis!.map((l) => [
              `${l.method} ${l.path}`, l.toRepo || "—",
              <span key="f" className="font-mono text-[10px]">{l.fromFile}</span>,
            ])}
          />
        </div>
      )}
    </>
  );
}

/** 受影响但没有测试保护的函数（手册 4.6 的清单，静态估算） */
export function ImpactUntestedMethods({ result }: { result: ImpactResult }) {
  const items = result.untestedAffectedMethods ?? [];
  if (items.length === 0) return null;
  return (
    <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50/40 p-3">
      <div className="mb-1.5 text-xs font-medium text-rose-700">
        受影响但没有测试保护的方法（{items.length}）——回归时优先人工验证
      </div>
      <Table
        cols={["方法", "文件:行"]}
        rows={items.map((m) => [
          <span key="id" className="font-mono text-[11px]">{m.method}</span>,
          <span key="f" className="font-mono text-[10px]">{m.file}:{m.line}</span>,
        ])}
      />
    </div>
  );
}

/** 代码关联命中的用例说明（用例↔代码关联在「调用链 → 符号详情」中建立） */
export function ImpactCodeLinkedNote({ result }: { result: ImpactResult }) {
  const linked = result.codeLinkedCases ?? [];
  if (linked.length === 0) return null;
  return (
    <div className="mb-4 flex flex-wrap items-center gap-1.5 text-[11px] text-ink-500">
      <Tag t={`代码关联用例 ${linked.length}`} c="blue" dot={false} />
      {linked.map((c) => (
        <span key={c.caseId} className="rounded bg-ink-50 px-1.5 py-0.5 font-mono text-[10px]">
          {c.caseId} · {c.methodId}
        </span>
      ))}
      <span className="text-ink-400">已并入上方「应重跑用例」</span>
    </div>
  );
}