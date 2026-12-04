import { useMemo, useState } from "react";
import { requirementsApi } from "@/api";
import type { AppMinePreview, MinePreview } from "@/api/requirements";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Empty, Modal, Tag } from "@/components/ui";

const TYPE_LABEL: Record<string, string> = {
  functional: "功能用例", api: "API 用例", ui: "UI/H5 用例", unit: "单元测试", mp: "小程序用例", app: "App 用例",
};

type Detect = Awaited<ReturnType<typeof requirementsApi.mineDetect>>;
type CaseGen = { created: number; byType: Record<string, number>; skipped: number; platforms: string[]; error?: string; requirements?: number };
type NormalizedModule = {
  key: string;
  service: string;
  title: string;
  featureCount: number;
  features: Array<{ spine: string; title: string; hint: string }>;
  exists: boolean;
};

/** 需求挖掘预览 Modal：接口资产工程走 API 聚类，纯 App 工程走手测清单/页面代码逆向。 */
export function MineModal({ open, onClose, onApplied }: {
  open: boolean;
  onClose: () => void;
  onApplied: () => void;
}) {
  const { toast } = useApp();
  const { data: detect, loading: detectLoading } = useAsync<Detect | null>(
    () => (open ? requirementsApi.mineDetect().catch(() => null) : Promise.resolve(null)),
    [open], null);
  // 只有纯 App 工程走 App 挖掘；混合工程仍按接口资产聚类，避免漏掉后端接口。
  const isAppMode = useMemo(() => {
    const platforms = detect?.platforms ?? [];
    return platforms.length > 0 && platforms.every((p) => p === "app");
  }, [detect]);
  const { data: preview, loading } = useAsync<MinePreview | AppMinePreview | null>(
    () => {
      if (!open || !detect) return Promise.resolve(null);
      const request = isAppMode ? requirementsApi.mineAppPreview() : requirementsApi.minePreview();
      return request.catch(() => null);
    },
    [open, detect, isAppMode], null);
  const [excluded, setExcluded] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  /** 是否同步生成用例（默认勾选） */
  const [genCases, setGenCases] = useState(true);
  const [result, setResult] = useState<{ message: string; caseGen?: CaseGen } | null>(null);

  const modules = useMemo<NormalizedModule[]>(() => {
    if (!preview) return [];
    if (isAppMode) {
      const app = preview as AppMinePreview;
      return app.systems.flatMap((s) => s.modules.map((m) => ({
        key: `${m.service}/${m.key}`,
        service: m.service,
        title: m.title,
        featureCount: m.featureCount ?? m.features.length,
        features: m.features.map((f) => ({ spine: f.spine, title: f.title, hint: f.evidence })),
        exists: m.exists,
      })));
    }
    const api = preview as MinePreview;
    return api.systems.flatMap((s) => s.modules.map((m) => ({
      key: `${m.service}/${m.key}`,
      service: m.service,
      title: m.title,
      featureCount: m.features.length,
      features: m.features.map((f) => ({
        spine: f.spine,
        title: f.title,
        hint: f.apis.map((a) => `${a.method} ${a.path}`).join("\n"),
      })),
      exists: m.exists,
    })));
  }, [preview, isAppMode]);

  const grouped = useMemo(() => {
    const map = new Map<string, NormalizedModule[]>();
    for (const m of modules) {
      const list = map.get(m.service) ?? [];
      list.push(m);
      map.set(m.service, list);
    }
    return [...map.entries()];
  }, [modules]);

  const moduleCount = useMemo(() => ({
    total: modules.length,
    selected: modules.filter((m) => !excluded.has(m.key)).length,
  }), [modules, excluded]);

  const summary = useMemo(() => {
    if (!preview) return "";
    if (isAppMode) {
      const app = preview as AppMinePreview;
      const sources = app.stats.sources.join(" / ") || "代码语义";
      return `依据 ${sources} 逆向出 ${app.stats.modules} 个功能模块、${app.stats.features} 个功能点。App 工程只调用外部接口、仓库内不提供服务端实现，因此不产出接口资产；已挖掘的 ${app.stats.existingModules} 个模块重跑只同步不重复。`;
    }
    const api = preview as MinePreview;
    return `依据 ${api.stats.apis} 个已扫描接口聚类出 ${api.stats.modules} 个业务模块、${api.stats.features} 个功能点；角色由鉴权要求推断，标题可落库后在需求详情修改。已挖掘过的模块（${api.stats.existingModules} 个）重跑只同步不重复。`;
  }, [preview, isAppMode]);

  const toggle = (key: string) => {
    const next = new Set(excluded);
    if (next.has(key)) next.delete(key); else next.add(key);
    setExcluded(next);
  };

  const apply = async () => {
    if (!preview) return;
    const selected = modules.filter((m) => !excluded.has(m.key)).map((m) => m.key);
    setBusy(true);
    try {
      // 全选时传 null（后端默认全部），否则传选中清单
      const r = isAppMode
        ? await requirementsApi.mineAppApply(excluded.size === 0 ? undefined : selected, { generateCases: genCases })
        : await requirementsApi.mineApply(excluded.size === 0 ? undefined : selected, { generateCases: genCases });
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
    <Modal open={open} title={isAppMode ? "从 App 工程挖掘需求" : "从代码挖掘需求"} width="max-w-3xl" onClose={onClose}
      footer={<>
        <span className="mr-auto text-[11px] text-ink-400">
          {preview ? `已选 ${moduleCount.selected}/${moduleCount.total} 个模块 · 需求进待评审队列` : ""}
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
                  {Object.entries(result.caseGen.byType ?? {}).map(([t, n]) => (
                    <Tag key={t} t={`${TYPE_LABEL[t] ?? t} ${n}`} c="blue" dot={false} />
                  ))}
                </div>
                <div className="text-[10px] text-ink-400">
                  检测到的工程：{(result.caseGen.platforms ?? []).join(" / ")} · 用例请到「测试用例 → 用例评审」确认后入库
                </div>
              </div>
            )
          ) : (
            <div className="text-[11px] text-ink-500">未生成用例（未勾选或无可生成的工程）</div>
          )}
        </div>
      )}
      {!result && (loading || detectLoading) && (
        <div className="py-10 text-center text-[12px] text-ink-400">
          {isAppMode ? "正在从手测清单/页面代码逆向功能模块…" : "正在分析接口资产…"}
        </div>
      )}
      {!result && !loading && !detectLoading && !preview && (
        <Empty text={isAppMode
          ? "未识别到 App 功能模块：请确认已克隆 App 仓库且 docs/manual-test.md 或 lib/features 存在"
          : "暂无可挖掘的接口资产：请先在「仓库接入」完成克隆并执行代码扫描"} />
      )}
      {!result && preview && moduleCount.total === 0 && (
        <Empty text={isAppMode ? "未从手测清单/页面代码识别到功能模块" : "接口资产为空，无法聚类出业务模块"} />
      )}
      {!result && preview && moduleCount.total > 0 && (
        <div className="max-h-[55vh] space-y-3 overflow-auto pr-1">
          <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] leading-5 text-ink-500">{summary}</div>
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
          {grouped.map(([service, mods]) => (
            <div key={service}>
              <div className="mb-1.5 flex items-center gap-2">
                <Tag t="系统" c="blue" dot={false} />
                <span className="font-mono text-[11px] font-medium text-ink-700">{service}</span>
              </div>
              <div className="space-y-1.5 pl-1">
                {mods.map((m) => {
                  const off = excluded.has(m.key);
                  return (
                    <div key={m.key} className={`rounded-lg border px-3 py-2 ${off ? "border-line opacity-45" : "border-line"}`}>
                      <label className="flex cursor-pointer items-center gap-2">
                        <input type="checkbox" checked={!off} onChange={() => toggle(m.key)} className="accent-brand-500" />
                        <span className="text-[12px] font-medium text-ink-800">{m.title}</span>
                        <span className="text-[10px] text-ink-400">{m.featureCount} 功能点</span>
                        {m.exists && <Tag t="已挖掘·将同步" c="green" dot={false} />}
                      </label>
                      {!off && (
                        <div className="mt-1.5 flex flex-wrap gap-1 pl-6">
                          {m.features.map((f) => (
                            <span key={f.spine} title={f.hint}
                              className="rounded bg-ink-100 px-1.5 py-0.5 text-[10px] text-ink-600">
                              {f.title}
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
