import { useMemo, useState } from "react";
import { requirementsApi } from "@/api";
import type { MinePreview } from "@/api/requirements";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Empty, Modal, Tag } from "@/components/ui";

const TYPE_LABEL: Record<string, string> = {
  functional: "功能用例", api: "API 用例", ui: "UI/H5 用例", unit: "单元测试", mp: "小程序用例", app: "App 用例",
};

/** 需求挖掘预览 Modal：系统→业务模块→功能点 树，勾选模块后落库（进待评审/待确认） */
export function MineModal({ open, onClose, onApplied }: {
  open: boolean;
  onClose: () => void;
  onApplied: () => void;
}) {
  const { toast } = useApp();
  const { data: preview, loading } = useAsync<MinePreview | null>(
    () => (open ? requirementsApi.minePreview().catch(() => null) : Promise.resolve(null)),
    [open], null);
  const [excluded, setExcluded] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  /** 是否同步生成用例（默认勾选） */
  const [genCases, setGenCases] = useState(true);
  const [result, setResult] = useState<{
    message: string;
    caseGen?: { created: number; byType: Record<string, number>; skipped: number; platforms: string[]; error?: string };
  } | null>(null);
  const { data: detect } = useAsync(
    () => (open ? requirementsApi.mineDetect().catch(() => null) : Promise.resolve(null)),
    [open], null as Awaited<ReturnType<typeof requirementsApi.mineDetect>> | null);

  const moduleCount = useMemo(() => {
    if (!preview) return { total: 0, selected: 0 };
    const all = preview.systems.flatMap((s) => s.modules.map((m) => `${m.service}/${m.key}`));
    const selected = all.filter((k) => !excluded.has(k));
    return { total: all.length, selected: selected.length };
  }, [preview, excluded]);

  const toggle = (key: string) => {
    const next = new Set(excluded);
    if (next.has(key)) next.delete(key); else next.add(key);
    setExcluded(next);
  };

  const apply = async () => {
    if (!preview) return;
    const all = preview.systems.flatMap((s) => s.modules.map((m) => `${m.service}/${m.key}`));
    const selected = all.filter((k) => !excluded.has(k));
    setBusy(true);
    try {
      // 全选时传 null（后端默认全部），否则传选中清单
      const r = await requirementsApi.mineApply(excluded.size === 0 ? undefined : selected, { generateCases: genCases });
      toast(r.message);
      onApplied();
      setResult({ message: r.message, caseGen: r.caseGen });
    } catch (e) {
      toast(e instanceof Error ? e.message : "挖掘落库失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title="从代码挖掘需求" width="max-w-3xl" onClose={onClose}
      footer={<>
        <span className="mr-auto text-[11px] text-ink-400">
          {preview ? `已选 ${moduleCount.selected}/${moduleCount.total} 个模块 · 需求进待评审，关系进待确认队列` : ""}
        </span>
        <Btn v="ghost" onClick={() => { setResult(null); onClose(); }}>{result ? "完成" : "取消"}</Btn>
        {!result && (
        <Btn loading={busy} disabled={!preview || moduleCount.selected === 0} onClick={() => void apply()}>
          确认生成
        </Btn>
        )}
      </>}>
      {result && (
        <div className="space-y-3">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 px-3 py-2 text-[12px] text-emerald-800">
            {result.message}
          </div>
          {result.caseGen ? (
            result.caseGen.error ? (
              <div className="rounded-lg border border-rose-200 bg-rose-50/50 px-3 py-2 text-[11px] text-rose-700">
                用例生成失败：{result.caseGen.error}
              </div>
            ) : (
              <div className="space-y-2">
                <div className="text-[12px] font-medium text-ink-800">
                  已生成 {result.caseGen.created} 条用例草稿（全部待评审）
                  {result.caseGen.skipped > 0 ? ` · 跳过重复 ${result.caseGen.skipped} 条` : ""}
                </div>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(result.caseGen.byType).map(([t, n]) => (
                    <Tag key={t} t={`${TYPE_LABEL[t] ?? t} ${n}`} c="blue" dot={false} />
                  ))}
                </div>
                <div className="text-[10px] text-ink-400">
                  检测到的工程：{result.caseGen.platforms.join(" / ")} · 用例请到「测试用例 → 用例评审」确认后入库
                </div>
              </div>
            )
          ) : (
            <div className="text-[11px] text-ink-500">未生成用例（未勾选或无可生成的工程）</div>
          )}
        </div>
      )}
      {!result && loading && <div className="py-10 text-center text-[12px] text-ink-400">正在分析接口资产…</div>}
      {!result && !loading && !preview && <Empty text="暂无可挖掘的接口资产：请先在「仓库接入」完成克隆并执行代码扫描" />}
      {!result && preview && preview.stats.modules === 0 && <Empty text="接口资产为空，无法聚类出业务模块" />}
      {!result && preview && preview.stats.modules > 0 && (
        <div className="max-h-[55vh] space-y-3 overflow-auto pr-1">
          <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-500">
            依据 {preview.stats.apis} 个已扫描接口聚类出 {preview.stats.modules} 个业务模块、
            {preview.stats.features} 个功能点；角色由鉴权要求推断，标题可落库后在需求详情修改。
            已挖掘过的模块（{preview.stats.existingModules} 个）重跑只同步不重复。
          </div>
          {/* 同步生成用例（默认勾选）：按工程类型矩阵决定生成哪些类型 */}
          <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-line px-3 py-2.5">
            <input type="checkbox" className="mt-0.5 accent-brand-500" checked={genCases}
              onChange={(e) => setGenCases(e.target.checked)} />
            <span className="min-w-0 flex-1">
              <span className="text-[12px] font-medium text-ink-800">同时生成测试用例（草稿，待评审后入库）</span>
              <span className="mt-0.5 block text-[10px] leading-4 text-ink-500">
                {detect?.platforms?.length
                  ? `检测到 ${detect.platforms.join(" / ")} 工程 → 将生成 ${detect.caseTypes.map((t) => TYPE_LABEL[t] ?? t).join(" / ")} 用例；未检测到的端（如小程序/App）不生成。每模块每类型上限 50 条。`
                  : "检测工程类型中…"}
              </span>
            </span>
          </label>
          {preview.systems.map((sys) => (
            <div key={sys.service}>
              <div className="mb-1.5 flex items-center gap-2">
                <Tag t="系统" c="blue" dot={false} />
                <span className="font-mono text-[11px] font-medium text-ink-700">{sys.service}</span>
              </div>
              <div className="space-y-1.5 pl-1">
                {sys.modules.map((m) => {
                  const key = `${m.service}/${m.key}`;
                  const off = excluded.has(key);
                  return (
                    <div key={key} className={`rounded-lg border px-3 py-2 ${off ? "border-line opacity-45" : "border-line"}`}>
                      <label className="flex cursor-pointer items-center gap-2">
                        <input type="checkbox" checked={!off} onChange={() => toggle(key)} className="accent-brand-500" />
                        <span className="text-[12px] font-medium text-ink-800">{m.title}</span>
                        <span className="text-[10px] text-ink-400">{m.apiCount} 接口 · {m.features.length} 功能点</span>
                        {m.exists && <Tag t="已挖掘·将同步" c="green" dot={false} />}
                      </label>
                      {!off && (
                        <div className="mt-1.5 flex flex-wrap gap-1 pl-6">
                          {m.features.map((f) => (
                            <span key={f.spine}
                              title={f.apis.map((a) => `${a.method} ${a.path}`).join("\n")}
                              className="rounded bg-ink-100 px-1.5 py-0.5 text-[10px] text-ink-600">
                              {f.title}
                              <span className="ml-1 text-ink-400">{f.apis.length}</span>
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
