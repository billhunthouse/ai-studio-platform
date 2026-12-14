import type { ApiCaseGenResult } from "@/api/api-test";
import type {
  ApiCatalogAutoPreview, ApiDuplicateResult, ApiEndpoint, HttpMethod,
} from "@/api/types";
import { Btn, Field, Input, Modal, Select, Tag } from "@/components/ui";
import { PerfImportModal } from "./api/PerfImportModal";
import { SyncPreviewModal } from "./api/SyncPreviewModal";
import { SourceDetailDrawer } from "./api/SourceDetailDrawer";
import { DuplicateGroupsModal } from "./api/DuplicateGroupsModal";
import { CatalogAutoModal } from "./api/CatalogAutoModal";

const METHODS: HttpMethod[] = ["GET", "POST", "PUT", "DELETE", "PATCH"];
export interface ApiManageDialogsProps {
  createOpen: boolean;
  onCloseCreate: () => void;
  form: { method: HttpMethod; path: string; name: string; module: string };
  onForm: (form: { method: HttpMethod; path: string; name: string; module: string }) => void;
  onCreate: () => void;
  genResult: ApiCaseGenResult | null;
  onCloseGen: () => void;
  onOpenCases: () => void;
  perfOpen: boolean;
  onClosePerf: () => void;
  apis: ApiEndpoint[];
  syncOpen: boolean;
  onCloseSync: () => void;
  onSyncApplied: () => void;
  sourceEndpoint: ApiEndpoint | null;
  onCloseSource: () => void;
  duplicateOpen: boolean;
  duplicates: ApiDuplicateResult | null;
  duplicateBusy: boolean;
  onCloseDuplicate: () => void;
  onMergeDuplicate: (targetId: string, sourceId: string) => Promise<void>;
  renameOpen: boolean;
  renameTo: string;
  renameFrom: string;
  renaming: boolean;
  onCloseRename: () => void;
  onRenameTo: (value: string) => void;
  onRename: () => void;
  addOpen: boolean;
  addPath: string;
  addParent: string;
  adding: boolean;
  onCloseAdd: () => void;
  onAddPath: (value: string) => void;
  onAdd: () => void;
  autoOpen: boolean;
  autoPreview: ApiCatalogAutoPreview | null;
  autoLoading: boolean;
  autoApplying: boolean;
  onCloseAuto: () => void;
  onApplyAuto: () => void;
}

/** 接口管理弹窗集合：新建/导入/生成结果/同步/来源/重复/目录。 */
export function ApiManageDialogs(p: ApiManageDialogsProps) {
  return (
    <>
      <Modal open={p.createOpen} title="新建接口" onClose={p.onCloseCreate}
        footer={<><Btn v="ghost" onClick={p.onCloseCreate}>取消</Btn><Btn onClick={p.onCreate}>创建</Btn></>}>
        <div className="space-y-3">
          <div className="grid grid-cols-3 gap-3">
            <Field label="方法"><Select opts={METHODS} className="w-full" value={p.form.method}
              onChange={(event) => p.onForm({ ...p.form, method: event.target.value as HttpMethod })} /></Field>
            <Field label="模块"><Input className="w-full" value={p.form.module}
              onChange={(event) => p.onForm({ ...p.form, module: event.target.value })} /></Field>
            <Field label="名称"><Input className="w-full" value={p.form.name}
              onChange={(event) => p.onForm({ ...p.form, name: event.target.value })} /></Field>
          </div>
          <Field label="路径"><Input className="w-full font-mono" value={p.form.path}
            onChange={(event) => p.onForm({ ...p.form, path: event.target.value })} placeholder="/api/v1/..." /></Field>
        </div>
      </Modal>

      <Modal open={!!p.genResult} title="接口用例生成 · 自检结果" onClose={p.onCloseGen} width="max-w-3xl"
        footer={p.genResult && p.genResult.created === 0 && ((p.genResult.skipped ?? 0) > 0 || (p.genResult.updated ?? 0) > 0)
          ? <Btn onClick={() => { p.onCloseGen(); p.onOpenCases(); }}>去接口用例页查看</Btn>
          : undefined}>
        {p.genResult && (
          <div className="space-y-3">
            <div className="rounded-lg bg-ink-50 px-3 py-2 text-[12px] text-ink-700">{p.genResult.message}</div>
            {p.genResult.created === 0 && (p.genResult.updated ?? 0) > 0 && (
              <div className="rounded-lg border border-emerald-200 bg-emerald-50/60 px-3 py-2 text-[11px] leading-5 text-emerald-800">
                这次没有新增用例，但系统已为 {p.genResult.updated} 条已有用例补齐了数据库校验等证据，接口的必测项覆盖已刷新。
              </div>
            )}
            {p.genResult.created === 0 && (p.genResult.skipped ?? 0) > 0 && (
              <div className="rounded-lg border border-amber-200 bg-amber-50/60 px-3 py-2 text-[11px] leading-5 text-amber-800">
                <div className="font-medium">为什么没有新增？</div>
                <div className="mt-0.5">
                  系统已经为这个接口生成过 {p.genResult.skipped} 条内容相同的用例（标题、类型和校验点都一样），所以这次没有重复创建。
                  这不是生成失败。如需补充新场景，请到接口用例页修改已有用例，或手动新增。
                </div>
              </div>
            )}
            <div className="max-h-[55vh] space-y-2 overflow-auto">
              {p.genResult.cases.map((item) => {
                const run = p.genResult?.runs.find((row) => row.caseId === item.id);
                return (
                  <div key={item.id} className="rounded-lg border border-line px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[10px] text-ink-400">{item.id}</span>
                      <span className="text-[12px] font-medium text-ink-800">{item.title}</span>
                      <Tag t={item.type} dot={false} /><Tag t={item.priority} dot={false} />
                      {run && <Tag t={run.verdict} dot={false} />}
                    </div>
                    <div className="mt-1.5 space-y-0.5 pl-1">
                      {item.assertions.map((assertion, index) => {
                        const result = run?.assertions?.[index];
                        return (
                          <div key={index} className="flex items-center gap-1.5 font-mono text-[10px] text-ink-600">
                            {run && <span className={result?.pass ? "text-emerald-600" : "text-rose-600"}>{result?.pass ? "✓" : "✗"}</span>}
                            <span className="text-ink-400">{assertion.type}</span>
                            <span>{assertion.expression !== "-" ? assertion.expression : ""}</span>
                            <span className="text-ink-500">期望 {assertion.expected}</span>
                            {run && !result?.pass && <span className="text-rose-600">实际 {result?.actual}</span>}
                          </div>
                        );
                      })}
                    </div>
                    {run && run.verdict !== "通过" && run.detail && (
                      <div className="mt-1.5 rounded bg-rose-50 px-2 py-1 text-[10px] text-rose-700">{run.detail}</div>
                    )}
                  </div>
                );
              })}
            </div>
            <div className="text-[10px] text-ink-400">用例状态为「草稿」，前往 测试用例 → 用例评审 通过后进入正式库</div>
          </div>
        )}
      </Modal>

      <PerfImportModal open={p.perfOpen} apis={p.apis} onClose={p.onClosePerf} />
      <SyncPreviewModal open={p.syncOpen} onClose={p.onCloseSync} onApplied={p.onSyncApplied} />
      <SourceDetailDrawer endpoint={p.sourceEndpoint} open={!!p.sourceEndpoint} onClose={p.onCloseSource} />
      <DuplicateGroupsModal open={p.duplicateOpen} result={p.duplicates} busy={p.duplicateBusy}
        onClose={p.onCloseDuplicate} onMerge={p.onMergeDuplicate} />

      <Modal open={p.renameOpen} title="重命名接口目录" onClose={p.onCloseRename}
        footer={<><Btn v="ghost" onClick={p.onCloseRename}>取消</Btn><Btn loading={p.renaming} onClick={p.onRename}>保存</Btn></>}>
        <div className="space-y-3">
          <Field label="目录路径" hint="使用 / 分隔业务域与模块；目标目录已存在时自动合并">
            <Input className="w-full font-mono text-[12px]" value={p.renameTo}
              onChange={(event) => p.onRenameTo(event.target.value)} placeholder="电商核心/仓库管理" />
          </Field>
          <div className="text-[11px] text-ink-400">当前目录：<code className="text-ink-600">{p.renameFrom}</code></div>
        </div>
      </Modal>

      <Modal open={p.addOpen} title="新建接口目录" onClose={p.onCloseAdd}
        footer={<><Btn v="ghost" onClick={p.onCloseAdd}>取消</Btn><Btn loading={p.adding} onClick={p.onAdd}>创建</Btn></>}>
        <div className="space-y-3">
          <Field label="目录路径" hint="格式：业务域/模块，例如 电商核心/仓库管理">
            <Input className="w-full font-mono text-[12px]" value={p.addPath}
              onChange={(event) => p.onAddPath(event.target.value)} placeholder="电商核心/仓库管理" />
          </Field>
          {p.addParent && <div className="text-[11px] text-ink-400">父目录：<code className="text-ink-600">{p.addParent}</code></div>}
        </div>
      </Modal>
      <CatalogAutoModal open={p.autoOpen} preview={p.autoPreview} loading={p.autoLoading}
        applying={p.autoApplying} onClose={p.onCloseAuto} onApply={p.onApplyAuto} />
    </>
  );
}
