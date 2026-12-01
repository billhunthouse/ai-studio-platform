import { useState } from "react";
import { dataFactoryApi } from "@/api";
import type { DataSet } from "@/api/types";
import { useApp } from "@/store/app";
import { Btn, Card, Table, Tag } from "@/components/ui";
import { DetailDrawer } from "@/components/business";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

/** 数据产出：参数化数据集（可导出/绑定用例）与环境实例（manifest + TTL 回收 + 残留清单） */
export function DatasetsTab({ datasets, reload }: { datasets: DataSet[]; reload: () => void }) {
  const { toast, setDockOpen } = useApp();
  const [detail, setDetail] = useState<DataSet | null>(null);

  const exportCsv = async (d: DataSet) => {
    try {
      downloadBlob(await dataFactoryApi.exportCsv(d.id), `${d.name}.csv`);
      toast("已导出 CSV");
    } catch (err) {
      toast(err instanceof Error ? err.message : "导出失败");
    }
  };

  const reclaim = async (d: DataSet) => {
    if (!window.confirm(`按 manifest 回收「${d.name}」的 ${d.manifest?.length ?? 0} 项数据？`)) return;
    setDockOpen(true);
    await dataFactoryApi.reclaim(d.id);
    toast("回收任务已派发");
  };

  return (
    <Card title="数据产出">
      <Table
        cols={["名称", "形态", "条数", "创建时间", "TTL", "状态", ""]}
        rows={datasets.map((d) => [
          d.name,
          <Tag key="k" t={d.kind === "dataset" ? "参数化数据集" : "环境实例"} c={d.kind === "dataset" ? "blue" : "amber"} dot={false} />,
          String(d.rowCount),
          d.createdAt,
          d.ttlAt || "—",
          d.kind === "dataset"
            ? <Tag key="s" t="零副作用" c="green" dot={false} />
            : d.reclaimed
              ? <Tag key="s" t={`已回收 ${d.reclaimedCount ?? 0}`} c="green" dot={false} />
              : <Tag key="s" t="待回收" c="amber" dot={false} />,
          <span key="a" className="flex gap-1">
            <Btn v="ghost" onClick={() => setDetail(d)}>详情</Btn>
            {d.kind === "dataset" && <Btn v="ghost" onClick={() => void exportCsv(d)}>导出 CSV</Btn>}
            {d.kind === "env-instance" && !d.reclaimed && <Btn v="ghost" onClick={() => void reclaim(d)}>回收</Btn>}
          </span>,
        ])}
      />
      {datasets.length === 0 && (
        <div className="px-4 py-6 text-center text-xs text-ink-400">
          暂无数据产出。数据集会在这里导出 CSV 或在接口调试中按行参数化执行。
        </div>
      )}

      <DetailDrawer
        open={!!detail}
        title={detail ? `数据产出 · ${detail.id}` : ""}
        onClose={() => setDetail(null)}
        fields={detail ? [
          { label: "名称", value: detail.name },
          { label: "形态", value: detail.kind === "dataset" ? "参数化数据集" : "环境实例" },
          { label: "数据分级", value: detail.grade },
          { label: "条数", value: String(detail.rowCount) },
          { label: "创建时间", value: detail.createdAt },
          { label: "TTL", value: detail.ttlAt || "—" },
        ] : []}
      >
        {detail?.kind === "dataset" && detail.rows.length > 0 && (
          <div>
            <div className="mb-1.5 text-xs text-ink-500">数据行（前 20 行）</div>
            <div className="max-h-72 overflow-auto">
              <Table
                cols={detail.columns}
                rows={detail.rows.slice(0, 20).map((row) => detail.columns.map((c) => String(row[c] ?? "")))}
              />
            </div>
          </div>
        )}
        {detail?.kind === "env-instance" && (
          <div className="space-y-3">
            <div>
              <div className="mb-1.5 text-xs text-ink-500">产物清单（manifest）</div>
              <Table
                cols={["轮次", "步骤", "接口", "资源 ID", "删除路径"]}
                rows={(detail.manifest ?? []).slice(0, 50).map((m) => [
                  String(m.round), m.step, `${m.method} ${m.path}`, m.resourceId, m.deletePath || "—",
                ])}
              />
            </div>
            {(detail.residual ?? []).length > 0 && (
              <div>
                <div className="mb-1.5 text-xs text-rose-600">残留清单（需人工清理）</div>
                <Table cols={["资源 ID", "原因"]} rows={(detail.residual ?? []).map((r) => [r.resourceId, r.reason])} />
              </div>
            )}
          </div>
        )}
      </DetailDrawer>
    </Card>
  );
}