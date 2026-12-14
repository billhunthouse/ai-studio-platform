import type { ApiReportDetail } from "@/api/types";
import { Btn, Table } from "@/components/ui";
import { cx } from "@/lib/cx";

type Kind = "pass" | "fail" | "skip";

export function Chevron({ open }: { open: boolean }) {
  return (
    <svg viewBox="0 0 16 16" className={cx("h-3 w-3 shrink-0 text-ink-400 transition-transform", open && "rotate-90")}
      fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
      <path d="m6 3.5 4.5 4.5L6 12.5" />
    </svg>
  );
}

export function StatusMark({ status }: { status: Kind }) {
  const color = status === "pass" ? "text-emerald-600 bg-emerald-50" : status === "fail" ? "text-rose-600 bg-rose-50" : "text-ink-400 bg-ink-50";
  return (
    <span className={cx("inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full", color)}>
      <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true">
        {status === "pass" ? <path d="m3.5 8 3 3 6-6" /> : null}
        {status === "fail" ? <><path d="m4.5 4.5 7 7" /><path d="m11.5 4.5-7 7" /></> : null}
        {status === "skip" ? <path d="M4 8h8" /> : null}
      </svg>
    </span>
  );
}


export function CaseAttachments({ detail, onViewBody }: {
  detail: ApiReportDetail; onViewBody: (body: string) => void;
}) {
  if (!detail.request && !detail.response && !detail.dbResult && !(detail.execLog ?? []).length) return null;
  return (
    <details className="mt-1 rounded-md bg-ink-50/70 px-2 py-1">
      <summary className="cursor-pointer text-[10px] text-ink-500">请求 / 响应 / 执行日志</summary>
      {detail.request && (
        <div className="mt-1 rounded bg-white px-2 py-1">
          <span className="text-[10px] text-ink-400">请求 </span>
          <code className="break-all text-[10px] text-ink-700">{detail.request.method} {detail.request.path}{detail.request.query ?? ""}</code>
          {detail.request.body !== undefined && <pre className="mt-1 max-h-28 overflow-auto font-mono text-[10px] text-ink-600">{JSON.stringify(detail.request.body, null, 2)}</pre>}
        </div>
      )}
      {detail.response && (
        <div className="mt-1 rounded bg-white px-2 py-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[10px] text-ink-400">响应 <code className="text-ink-700">HTTP {detail.response.http} · code={String(detail.response.code ?? "-")}</code></span>
            {detail.response.body && <Btn v="ghost" size="sm" onClick={() => onViewBody(detail.response?.body ?? "")}>格式化查看</Btn>}
          </div>
          {detail.response.body && <pre className="mt-1 max-h-32 overflow-auto font-mono text-[10px] text-ink-600">{detail.response.body}</pre>}
        </div>
      )}
      {detail.dbResult && (
        <details className="mt-1 rounded bg-white px-2 py-1">
          <summary className="cursor-pointer text-[10px] text-ink-500">数据库校验：{detail.dbResult.rowCount} 行</summary>
          <pre className="mt-1 max-h-24 overflow-auto font-mono text-[9px] text-ink-500">{detail.dbResult.sql}</pre>
          {detail.dbResult.columns.length > 0 && detail.dbResult.rows.length > 0 && (
            <>
              <div className="mt-1 max-h-72 overflow-auto rounded border border-ink-100">
                <Table cols={detail.dbResult.columns}
                  rows={detail.dbResult.rows.slice(0, 100).map((row) => row.map((cell, index) => <span key={index}>{cell ?? "NULL"}</span>))} />
              </div>
              {detail.dbResult.rows.length > 100 && (
                <div className="text-[9px] text-ink-400">结果共 {detail.dbResult.rowCount} 行，当前显示前 100 行</div>
              )}
            </>
          )}
        </details>
      )}
      {(detail.execLog ?? []).length > 0 && (
        <details className="mt-1 rounded bg-white px-2 py-1">
          <summary className="cursor-pointer text-[10px] text-ink-500">执行日志（{detail.execLog!.length}）</summary>
          <pre className="mt-1 max-h-32 overflow-auto text-[9px] leading-4 text-ink-600">{detail.execLog!.join("\n")}</pre>
        </details>
      )}
    </details>
  );
}
