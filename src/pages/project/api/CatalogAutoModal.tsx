import type { ApiCatalogAutoPreview } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";

/** 自动生成业务目录预览：先看建议，再确认应用。 */
export function CatalogAutoModal({ open, preview, loading, applying, onClose, onApply }: {
  open: boolean;
  preview: ApiCatalogAutoPreview | null;
  loading: boolean;
  applying: boolean;
  onClose: () => void;
  onApply: () => void;
}) {
  const items = preview?.items ?? [];
  return (
    <Modal open={open} title="自动生成业务目录" onClose={onClose} width="max-w-3xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn loading={applying} disabled={loading || items.length === 0} onClick={onApply}>
          应用 {items.length} 条调整
        </Btn>
      </>}>
      <div className="space-y-3">
        <div className="rounded-lg bg-ink-50 px-3 py-2 text-[11px] text-ink-500">
          按代码服务 / 业务模块 + 路径资源生成「业务域/模块」建议；人工目录不会被覆盖。应用后可继续重命名或手动调整。
        </div>
        {loading && <div className="py-10 text-center text-[11px] text-ink-400">正在生成目录建议…</div>}
        {!loading && items.length === 0 && (
          <div className="py-10 text-center text-[11px] text-ink-400">当前目录已是最佳建议，无需调整</div>
        )}
        {!loading && items.length > 0 && (
          <div className="max-h-[52vh] space-y-1 overflow-y-auto">
            {items.map((item) => (
              <div key={item.id} className="rounded-lg border border-line px-2.5 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Tag t={item.method} c="blue" dot={false} />
                  <code className="min-w-0 flex-1 truncate text-[11px] text-ink-700">{item.path}</code>
                  <span className="text-[10px] text-ink-400">{item.summary}</span>
                </div>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px]">
                  <span className="text-ink-400">原目录</span>
                  <code className="rounded bg-ink-50 px-1.5 py-0.5 text-ink-500">{item.from || "未归类"}</code>
                  <span className="text-ink-300">→</span>
                  <span className="text-ink-400">建议</span>
                  <code className="rounded bg-brand-50 px-1.5 py-0.5 text-brand-700">{item.to}</code>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </Modal>
  );
}
