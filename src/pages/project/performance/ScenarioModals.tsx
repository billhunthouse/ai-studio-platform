/** 场景编辑页的两个弹窗：从接口导入、发起压测确认。 */
import type { ApiEndpoint } from "@/api/types";
import { Btn, Modal, Tag } from "@/components/ui";

export function ScenarioModals({
  importOpen, onCloseImport, apis, picked, onTogglePick, onImport,
  runOpen, onCloseRun, targetUrl, threadLabel, issues, authorized, onAuthorized, busy, onStart,
}: {
  importOpen: boolean;
  onCloseImport: () => void;
  apis: ApiEndpoint[];
  picked: string[];
  onTogglePick: (id: string) => void;
  onImport: () => void;
  runOpen: boolean;
  onCloseRun: () => void;
  targetUrl: string;
  threadLabel: string;
  issues: string[];
  authorized: boolean;
  onAuthorized: (value: boolean) => void;
  busy: boolean;
  onStart: () => void;
}) {
  return (
    <>
      <Modal
        open={importOpen}
        title="从接口导入压测步骤"
        width="max-w-2xl"
        onClose={onCloseImport}
        footer={
          <>
            <Btn v="ghost" onClick={onCloseImport}>取消</Btn>
            <Btn onClick={onImport}>导入选中接口</Btn>
          </>
        }
      >
        <div className="max-h-[420px] space-y-1 overflow-auto">
          {apis.length === 0 && <div className="text-[12px] text-ink-400">接口管理中还没有接口</div>}
          {apis.map((api) => (
            <label key={api.id} className="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 hover:bg-ink-50">
              <input type="checkbox" checked={picked.includes(api.id)} onChange={() => onTogglePick(api.id)} />
              <Tag t={api.method} c="blue" dot={false} />
              <span className="font-mono text-[12px]">{api.path}</span>
              <span className="text-[11px] text-ink-400">{api.summary}</span>
            </label>
          ))}
        </div>
      </Modal>

      <Modal
        open={runOpen}
        title="发起压测"
        onClose={onCloseRun}
        footer={
          <>
            <Btn v="ghost" onClick={onCloseRun}>取消</Btn>
            <Btn loading={busy} disabled={issues.length > 0 || !authorized} onClick={onStart}>开始压测</Btn>
          </>
        }
      >
        <div className="space-y-2 text-[12px]">
          <div className="flex justify-between">
            <span className="text-ink-500">目标地址</span>
            <span className="font-mono">{targetUrl}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-ink-500">并发 / 时长</span>
            <span>{threadLabel}</span>
          </div>
          {issues.length > 0 && (
            <div className="rounded-lg border border-rose-200 bg-rose-50 p-2 text-rose-700">
              就绪检查未通过：{issues.join("；")}
            </div>
          )}
          <label className="flex cursor-pointer items-center gap-2 pt-1">
            <input type="checkbox" checked={authorized} onChange={(e) => onAuthorized(e.target.checked)} />
            已获得目标环境压测授权
          </label>
        </div>
      </Modal>
    </>
  );
}
